"""Recorded tau2-bench retail runs as Receipts snapshots.

Outside data: the conversations, the actions and the right answers were not
made by this project. `truth` is for scoring only; nothing that produces a
verdict may read it.
"""

from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from receipts.diff import diff
from receipts.snapshot import Snapshot

DEFAULT_PATH = Path(__file__).parent.parent / "bench" / "data" / "tau2_retail_gpt41.jsonl.gz"
PRODUCTS_PATH = DEFAULT_PATH.with_name("tau2_retail_products.json")
SPLITS = ("dev", "heldout")


def split_of(task_id: str) -> str:
    """Half the tasks are set aside. All trials of a task stay on one side."""
    digest = hashlib.sha256(task_id.encode("utf-8")).digest()
    return SPLITS[digest[0] % 2]


@dataclass(frozen=True)
class Truth:
    passed: bool          # the benchmark's verdict on the whole run
    state_ok: bool        # the benchmark's verdict on the end state
    expected: Snapshot    # the state a correct run would have left


@dataclass(frozen=True)
class Run:
    run_id: str
    task_id: str
    split: str
    conversation: list[dict[str, Any]]
    tool_log: list[dict[str, Any]]
    before: Snapshot
    after: Snapshot
    truth: Truth
    fault: str | None = None    # set when a fault was injected into the end state


def _run(row: dict[str, Any]) -> Run:
    before = Snapshot("tau2", "before", row["before"])
    expected = {}
    for name, records in row["before"].items():
        by_id = {r["id"]: r for r in records}
        by_id.update({r["id"]: r for r in row["truth"]["expected"][name]})
        expected[name] = list(by_id.values())
    return Run(
        run_id=row["run_id"],
        task_id=row["task_id"],
        split=split_of(row["task_id"]),
        conversation=row["conversation"],
        tool_log=row["tool_log"],
        before=before,
        after=Snapshot("tau2", "after", row["after"]),
        truth=Truth(
            passed=row["truth"]["passed"],
            state_ok=row["truth"]["state_ok"],
            expected=Snapshot("tau2", "expected", expected),
        ),
    )


def load_products(path: Path = PRODUCTS_PATH) -> dict[str, Any]:
    """The shop's product list as it was before every run."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_runs(path: Path = DEFAULT_PATH, split: str = "dev") -> list[Run]:
    """Load one split. "all" is for whole-set counts, never for tuning."""
    if split not in (*SPLITS, "all"):
        raise ValueError(f"split must be one of dev, heldout, all, not {split!r}")
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle]
    return [_run(r) for r in rows if split in ("all", split_of(r["task_id"]))]


def _changed(before: Snapshot, after: Snapshot) -> set[tuple[str, str]]:
    return {(c.collection, c.record_id) for c in diff(before, after).all_changes}


def failure_summary(runs: list[Run]) -> dict[str, int]:
    """How the failed runs failed. The last four rows can overlap."""
    failed = [r for r in runs if not r.truth.passed]
    wrong = [r for r in failed if not r.truth.state_ok]
    pairs = [(_changed(r.before, r.after), _changed(r.before, r.truth.expected)) for r in wrong]
    return {
        "runs": len(runs),
        "failed": len(failed),
        "failed_with_wrong_state": len(wrong),
        "failed_with_right_state": len(failed) - len(wrong),
        "nothing_changed_but_should_have": sum(not did and bool(should) for did, should in pairs),
        "a_record_was_not_changed": sum(bool(should - did) for did, should in pairs),
        "a_record_was_changed_wrongly": sum(bool(did - should) for did, should in pairs),
        "right_records_wrong_values": sum(not (did ^ should) for did, should in pairs),
    }
