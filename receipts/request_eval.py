"""Score the request check on recorded runs, with a model reading the request."""

from __future__ import annotations

from typing import Any, Callable

from receipts.compiler import CompileError
from receipts.model_client import ModelClient, ModelError
from receipts.request_check import check_request
from receipts.request_compiler import PROMPT_VERSION, compile_request
from receipts.tau2_data import Run

_MAX_FAILURES_IN_A_ROW = 3


def evaluate_requests(
    runs: list[Run],
    products: dict[str, Any],
    model: ModelClient,
    include_agent: bool = True,
    out: Callable[[str], object] = print,
) -> dict[str, int]:
    """Count verdicts against the answer key. API failures are not scored."""
    counts = {name: 0 for name in (
        "scored", "wrong_end_state", "caught", "false_verified",
        "right_end_state", "false_alarm", "cannot_tell", "unusable_replies",
        "prompt_tokens", "completion_tokens", "no_reply")}
    failures = 0
    for number, run in enumerate(runs, 1):
        facts, unclear = None, []
        try:
            request = compile_request(
                run.conversation, run.before, products, model, include_agent)
            facts, unclear = request.facts, request.unclear
            counts["prompt_tokens"] += request.reply.prompt_tokens or 0
            counts["completion_tokens"] += request.reply.completion_tokens or 0
        except ModelError as exc:
            out(f"[{number}/{len(runs)}] no reply: {exc}")
            counts["no_reply"] += 1
            failures += 1
            if failures >= _MAX_FAILURES_IN_A_ROW:
                out("Stopping after three failures in a row.")
                break
            continue
        except CompileError as exc:
            counts["unusable_replies"] += 1
            out(f"[{number}/{len(runs)}] unusable: {exc}")
        failures = 0
        verdict = check_request(facts, run.before, run.after, unclear)["verdict"]
        out(f"[{number}/{len(runs)}] task {run.task_id}: {verdict}")

        side = "right_end_state" if run.truth.state_ok else "wrong_end_state"
        counts["scored"] += 1
        counts[side] += 1
        if verdict == "cannot_tell":
            counts["cannot_tell"] += 1
        elif verdict == "contradicted":
            counts["false_alarm" if run.truth.state_ok else "caught"] += 1
        elif not run.truth.state_ok:
            counts["false_verified"] += 1
    out(f"prompt {PROMPT_VERSION}, agent messages {'included' if include_agent else 'left out'}")
    return counts
