"""The request check's upper limit: run it with facts taken from the answer key.

This is not how good Receipts is. It shows what the comparison itself would
miss, or wrongly flag, if a model read every request perfectly.
"""

from __future__ import annotations

from receipts.diff import diff
from receipts.request_check import PAYMENT_FIELD, Fact, check_request, view
from receipts.tau2_data import Run


def answer_key_facts(run: Run) -> list[Fact]:
    facts = []
    for change in diff(run.before, run.truth.expected).all_changes:
        was, want = view(change.before), view(change.after)
        facts += [Fact(change.collection, change.record_id, field, want.get(field))
                  for field in sorted(was.keys() | want.keys())
                  if was.get(field) != want.get(field)]
        history = change.before.get("payment_history")
        added = change.after.get("payment_history", [])[len(history or []):]
        if added:
            methods = sorted({entry["payment_method_id"] for entry in added})
            facts.append(Fact(change.collection, change.record_id, PAYMENT_FIELD, methods))
    return facts


def ceiling(runs: list[Run]) -> dict[str, object]:
    wrong = [r for r in runs if not r.truth.state_ok]
    right = [r for r in runs if r.truth.state_ok]

    def flagged(run: Run) -> bool:
        verdict = check_request(answer_key_facts(run), run.before, run.after)["verdict"]
        return verdict == "contradicted"

    missed = [r.run_id for r in wrong if not flagged(r)]
    alarms = [r.run_id for r in right if flagged(r)]
    return {"runs": len(runs), "wrong_end_state": len(wrong),
            "caught": len(wrong) - len(missed), "right_end_state": len(right),
            "false_alarms": len(alarms), "missed_ids": missed, "alarm_ids": alarms}
