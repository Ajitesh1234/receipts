"""Score every system on the same recorded runs, under a spending cap.

Runs are taken one at a time and every system judges a run before the next one
starts, so a benchmark that stops early still compares like with like.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from receipts.call_store import (
    BudgetReached, CallStore, NotRecorded, StoredModelClient, call_key, cost_usd,
    rough_tokens,
)
from receipts.compiler import CompileError
from receipts.faults import injected_runs
from receipts.judge import JudgeError, judge_system
from receipts.model_client import (
    Messages, ModelClient, ModelCutOff, ModelError, ModelReply,
)
from receipts.readback import readback_verdict
from receipts.request_eval import receipts_system
from receipts.tau2_data import Run, load_runs

DEFAULT_MODEL = "nvidia/Nemotron-3.5-Super-VL"
# readback uses no model.
SYSTEMS = ("readback", "receipts", "receipts-user-only", "judge-transcript", "judge-state",
           "readback+judge")
ROOT = Path(__file__).resolve().parent.parent
FREEZE_PATH = ROOT / "bench" / "results" / "heldout_opened.json"
_MAX_FAILURES_IN_A_ROW = 3
# Used only to estimate cost before any call has been made.
_GUESS_COMPLETION_TOKENS = 2000


class Refused(RuntimeError):
    """The benchmark will not start."""


def build_systems(names: list[str], products: dict[str, Any], model: ModelClient):
    """Name -> function from a run to a verdict."""
    def from_model(system):
        return lambda run: system(run)[0]

    def readback_then_judge():
        # The simplest rival: code catches a lost or altered save, and a judge
        # reading the transcript handles the rest. It makes no calls of its own.
        judge = from_model(judge_system(products, model, False))

        def decide(run):
            if readback_verdict(run, products) == "contradicted":
                return "contradicted"
            return judge(run)

        return decide

    makers = {
        "readback": lambda: lambda run: readback_verdict(run, products),
        "receipts": lambda: from_model(receipts_system(products, model, True)),
        "receipts-user-only": lambda: from_model(receipts_system(products, model, False)),
        "judge-transcript": lambda: from_model(judge_system(products, model, False)),
        "judge-state": lambda: from_model(judge_system(products, model, True)),
        "readback+judge": readback_then_judge,
    }
    unknown = [n for n in names if n not in makers]
    if unknown or not names:
        raise Refused(f"Unknown system {unknown}; choose from {', '.join(SYSTEMS)}")
    return {name: makers[name]() for name in names}


def select_runs(
    split: str, products: dict[str, Any], limit: int | None = None, injected: bool = True,
    disputed: bool = False,
) -> list[Run]:
    """Natural runs in a fixed mixed order, then the faults made from them.

    `disputed` keeps only the runs the benchmark calls wrong: the ones a person
    labelled, where the systems differ most.
    """
    natural = sorted(load_runs(split=split),
                     key=lambda r: hashlib.sha256(r.run_id.encode()).hexdigest())
    if disputed:
        natural, injected = [r for r in natural if not r.truth.state_ok], False
    if limit is not None:
        natural = natural[:max(limit, 0)]
    return natural + (injected_runs(natural, products) if injected else [])


class _Planner:
    """Stands in for the model to list the calls that are not saved yet."""

    def __init__(self, store: CallStore, model: str, settings: dict[str, Any]) -> None:
        self._store, self._model, self._settings = store, model, settings
        self.missing: dict[str, int] = {}

    def complete(self, messages: Messages) -> ModelReply:
        key = call_key(self._model, self._settings, messages)
        if key not in self._store.entries:
            self.missing[key] = rough_tokens(messages)
        raise NotRecorded("planning")


def estimate(
    runs: list[Run], names: list[str], products: dict[str, Any], store: CallStore,
    model: str, settings: dict[str, Any],
) -> tuple[int, float]:
    """(calls still to make, likely dollars). A guess, not a promise."""
    planner = _Planner(store, model, settings)
    for name, decide in build_systems(names, products, planner).items():
        if name == "readback":
            continue
        for run in runs:
            try:
                decide(run)
            except NotRecorded:
                pass
    done = [e["completion_tokens"] for e in store.entries.values()
            if e.get("requested_model") == model and e.get("settings") == settings]
    completion = sum(done) / len(done) if done else _GUESS_COMPLETION_TOKENS
    # rough_tokens is high on purpose; a likely figure is nearer four fifths.
    usd = sum(cost_usd(t * 0.8, completion) for t in planner.missing.values())
    return len(planner.missing), usd


def run_benchmark(
    runs: list[Run], systems: dict[str, Callable[[Run], str]],
    client: StoredModelClient, out: Callable[[str], object] = print,
) -> tuple[list[dict[str, Any]], str | None]:
    """One row per system per run, and why it stopped early if it did."""
    rows: list[dict[str, Any]] = []
    failures = 0
    for number, run in enumerate(runs, 1):
        verdicts = []
        for name, decide in systems.items():
            client.last_cost = 0.0
            unusable = False
            try:
                verdict = decide(run)
            except (CompileError, JudgeError, ModelCutOff):
                verdict, unusable = "cannot_tell", True
            except ModelError as exc:
                out(f"[{number}/{len(runs)}] {name}: no reply: {exc}")
                failures += 1
                if failures >= _MAX_FAILURES_IN_A_ROW:
                    return rows, "three calls in a row got no reply"
                continue
            except (BudgetReached, NotRecorded) as exc:
                return rows, str(exc)
            if name != "readback":
                failures = 0
            verdicts.append(f"{name}={verdict}")
            rows.append({
                "system": name, "set": "injected" if run.fault else "natural",
                "run_id": run.run_id, "task_id": run.task_id, "fault": run.fault,
                "state_ok": run.truth.state_ok, "verdict": verdict,
                "unusable": unusable, "cost_usd": client.last_cost,
            })
        label = f"task {run.task_id}" + (f" + {run.fault}" if run.fault else "")
        out(f"[{number}/{len(runs)}] {label}: {', '.join(verdicts)}"
            f"  (spent ${client.store.spent:.3f})")
    return rows, None


def fingerprint(root: Path = ROOT) -> str:
    """One hash of the code and data a verdict depends on."""
    digest = hashlib.sha256()
    files = sorted([*root.glob("receipts/*.py"), *root.glob("bench/data/*")])
    for path in files:
        digest.update(path.name.encode())
        data = path.read_bytes()
        if path.suffix != ".gz":
            data = data.replace(b"\r\n", b"\n")    # Windows checkouts
        digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()


def open_heldout(
    model: str, settings: dict[str, Any], path: Path = FREEZE_PATH, root: Path = ROOT
) -> None:
    """The first call on the held-out runs freezes code, data, model and settings."""
    now = {"fingerprint": fingerprint(root), "model": model, "settings": settings}
    if path.is_file():
        then = json.loads(path.read_text(encoding="utf-8"))
        changed = [k for k in now if then.get(k) != now[k]]
        if changed:
            raise Refused(
                f"The held-out runs were opened with a different {', '.join(changed)}. "
                "Put it back to finish that run; a changed system needs new held-out data.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    opened = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path.write_text(json.dumps({**now, "opened_at": opened}, indent=2) + "\n",
                    encoding="utf-8")
