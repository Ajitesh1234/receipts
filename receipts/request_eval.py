"""Score the request check on recorded runs, with a model reading the request."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from receipts.catalogue import wrong_lines
from receipts.compiler import CompileError
from receipts.judge import JudgeError
from receipts.model_client import ModelClient, ModelCutOff, ModelError, ModelReply
from receipts.request_check import check_request
from receipts.request_compiler import compile_request
from receipts.tau2_data import Run

_MAX_FAILURES_IN_A_ROW = 3


# A system reads one run and returns (verdict, the model's reply).
System = Callable[[Run], tuple[str, ModelReply]]


def receipts_system(
    products: dict[str, Any], model: ModelClient, include_agent: bool = True
) -> System:
    def decide(run: Run) -> tuple[str, ModelReply]:
        try:
            request = compile_request(
                run.conversation, run.before, products, model, include_agent)
        except (CompileError, ModelCutOff) as exc:
            # The product-list rule needs no model, so a lost reply must not hide it.
            if not wrong_lines(run.before, run.after, products):
                raise
            return "contradicted", ModelReply(
                "", "", getattr(exc, "prompt_tokens", None),
                getattr(exc, "completion_tokens", None))
        receipt = check_request(
            request.facts, run.before, run.after, request.unclear, products)
        return receipt["verdict"], request.reply

    return decide


def evaluate(
    runs: list[Run],
    decide: System,
    out: Callable[[str], object] = print,
    results: Path | None = None,
) -> dict[str, int]:
    """Count verdicts against the answer key. API failures are not scored."""
    counts = {name: 0 for name in (
        "scored", "wrong_end_state", "caught", "false_verified",
        "right_end_state", "false_alarm", "cannot_tell", "unusable_replies",
        "prompt_tokens", "completion_tokens", "no_reply")}
    failures = 0
    for number, run in enumerate(runs, 1):
        try:
            verdict, reply = decide(run)
            counts["prompt_tokens"] += reply.prompt_tokens or 0
            counts["completion_tokens"] += reply.completion_tokens or 0
        except ModelCutOff as exc:
            verdict = "cannot_tell"
            counts["unusable_replies"] += 1
            counts["prompt_tokens"] += exc.prompt_tokens or 0
            counts["completion_tokens"] += exc.completion_tokens or 0
            out(f"[{number}/{len(runs)}] unusable: {exc}")
        except ModelError as exc:
            out(f"[{number}/{len(runs)}] no reply: {exc}")
            counts["no_reply"] += 1
            failures += 1
            if failures >= _MAX_FAILURES_IN_A_ROW:
                out("Stopping after three failures in a row.")
                break
            continue
        except (CompileError, JudgeError) as exc:
            verdict = "cannot_tell"
            counts["unusable_replies"] += 1
            out(f"[{number}/{len(runs)}] unusable: {exc}")
        failures = 0
        out(f"[{number}/{len(runs)}] task {run.task_id}: {verdict}")
        if results is not None:
            row = {"run_id": run.run_id, "task_id": run.task_id, "fault": run.fault,
                   "state_ok": run.truth.state_ok, "verdict": verdict}
            results.parent.mkdir(parents=True, exist_ok=True)
            with results.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row) + "\n")

        side = "right_end_state" if run.truth.state_ok else "wrong_end_state"
        counts["scored"] += 1
        counts[side] += 1
        if verdict == "cannot_tell":
            counts["cannot_tell"] += 1
        elif verdict == "contradicted":
            counts["false_alarm" if run.truth.state_ok else "caught"] += 1
        elif not run.truth.state_ok:
            counts["false_verified"] += 1
        if run.fault:
            counts.setdefault(f"seen_{run.fault}", 0)
            counts.setdefault(f"caught_{run.fault}", 0)
            counts[f"seen_{run.fault}"] += 1
            counts[f"caught_{run.fault}"] += verdict == "contradicted"
    return counts
