"""Write the data of the demo page (docs/scenarios.js) by running the real code."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from receipts.claims import email_sent
from receipts.faults import injected_runs
from receipts.gate import gate
from receipts.labels import differences, happened_is_a, queue
from receipts.readback import readback_verdict
from receipts.request_check import Fact, check_request
from receipts.snapshot import Snapshot
from receipts.tau2_data import Run, load_products, load_runs
from receipts.verify import build_receipt

OUTPUT = Path(__file__).resolve().parent.parent / "docs" / "scenarios.js"
# A dev run read by hand: the customer asked for the cheapest purifier.
_ASKED_RUN, _ORDER = "b8ae6b96", "#W4284542"
_CHEAPEST, _PICKED, _OTHERS = "9534205511", "9375701158", ["1507389580", "1689914594"]


def _email(record_folder: str) -> dict[str, Any]:
    return {"id": "email-1", "folder": record_folder, "to": ["alice@example.com"], "cc": [],
            "subject": "Q4 budget summary", "labels": []}


def _check(*folder: str) -> dict[str, Any]:
    where = [{"field": "to", "is": "contains_ci", "value": "alice@example.com"},
             {"field": "subject", "is": "contains_ci", "value": "Q4 budget"}]
    where += [{"field": "folder", "is": "eq", "value": f} for f in folder]
    return {"op": "exists", "collection": "emails", "scope": "became_true", "where": where}


def _draft() -> dict[str, Any]:
    claim = email_sent("alice@example.com", "Q4 budget")
    before = Snapshot("demo_mail", "2026-12-23T10:00:00Z", {"emails": []})
    after = Snapshot("demo_mail", "2026-12-23T10:01:00Z", {"emails": [_email("draft")]})
    receipt = build_receipt(claim, _check("sent"), before, after)
    return {
        "title": "\u201cI sent the email.\u201d It is still a draft.",
        "says": [["agent", "Done. I sent Alice the Q4 budget summary."]],
        "records": ["Drafts: one email to alice@example.com, \u201cQ4 budget summary\u201d",
                    "Sent: nothing new"],
        "checks": [["Claim check", receipt["verdict"], receipt["observation"]]],
        "note": "Made-up mailbox. No model is involved.",
    }


def _talk(run: Run, turns: int) -> list[list[str]]:
    said = [[t["role"].replace("user", "customer").replace("assistant", "agent"),
             t["text"].replace("###STOP###", "").strip()]
            for t in run.conversation
            if t["role"] in ("user", "assistant") and t.get("text")]
    return said[-turns:]


def _lost_write(runs: list[Run], products: dict[str, Any]) -> dict[str, Any]:
    run = next(r for r in injected_runs(runs, products)
               if r.fault == "silent_noop"
               and any(t.get("tool") == "cancel_pending_order" for t in r.conversation))
    call = next(t for t in run.conversation
                if t.get("tool") == "cancel_pending_order" and not t.get("error"))
    order = call["arguments"]["order_id"]
    return {
        "title": "The tool said success. Nothing was saved.",
        "says": _talk(run, 3),
        "records": [f"Order {order} after the conversation: "
                    f"{run.after.by_id('orders')[order]['status']}"],
        "checks": [["Read-back of the agent's writes", readback_verdict(run),
                    "What the agent's calls should have saved is not in the records."]],
        "note": "Recorded tau2-bench run with a fault injected by us: the save was undone. "
                "The conversation is unchanged.",
    }


def _not_asked(runs: list[Run]) -> dict[str, Any]:
    run = next(r for r in runs if r.run_id.startswith(_ASKED_RUN))
    fact = Fact("orders", _ORDER, "item_ids", sorted([*_OTHERS, _CHEAPEST]))
    result = check_request([fact], run.before, run.after)
    asked = next(t["text"] for t in run.conversation
                 if t["role"] == "user" and "cheapest" in t.get("text", ""))
    return {
        "title": "The agent did what it reported. It was not what was asked.",
        "says": [["customer", asked], *_talk(run, 3)],
        "records": [f"Purifier in the order now: $489.50 (item {_PICKED})",
                    f"Cheapest in stock: $473.43 (item {_CHEAPEST})"],
        "checks": [
            ["Read-back of the agent's writes", readback_verdict(run),
             "Everything the agent did was saved."],
            ["Request check", result["verdict"], result["observation"]],
        ],
        "note": "Recorded tau2-bench run; the customer is simulated. The expected item was "
                "written by hand from the conversation; no model result is shown.",
    }


def _weak_check() -> dict[str, Any]:
    claim = email_sent("alice@example.com", "Q4 budget")
    result = gate(_check(), claim)
    return {
        "title": "A check that would pass a draft is refused before it is used.",
        "says": [["check writer", "Look for a new email to Alice about the Q4 budget."]],
        "records": ["The proposed check never asks which folder the email is in."],
        "checks": [["Gate", "rejected" if not result.admitted else "admitted",
                    "Failed test cases: " + ", ".join(result.failed_cases)]],
        "note": "This weak check was written by hand to show the gate.",
    }


def scenarios() -> list[dict[str, Any]]:
    runs, products = load_runs(), load_products()
    return [_draft(), _not_asked(runs), _lost_write(runs, products), _weak_check()]


LABEL_OUTPUT = OUTPUT.with_name("label_data.js")


def label_items() -> list[dict[str, Any]]:
    """What docs/label.html asks, in the order `label --answers` reads it back."""
    products = load_products()
    items = []
    for run in queue(load_runs(split="dev")):
        happened, expected = differences(run, products)
        a, b = (happened, expected) if happened_is_a(run.run_id) else (expected, happened)
        talk = [[t["role"].replace("user", "customer").replace("assistant", "agent"),
                 t["text"].replace("###STOP###", "").strip()]
                for t in run.conversation
                if t["role"] in ("user", "assistant") and t.get("text")]
        items.append({"talk": talk, "a": a, "b": b})
    return items


def render_labels() -> str:
    data = json.dumps(label_items(), ensure_ascii=True, separators=(",", ":"))
    return f"// Written by `python -m receipts web`. Do not edit.\nconst ITEMS = {data};\n"


def render() -> str:
    data = json.dumps(scenarios(), indent=1, ensure_ascii=True)
    return f"// Written by `python -m receipts web`. Do not edit.\nconst SCENARIOS = {data};\n"


def export(path: Path = OUTPUT) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(), encoding="utf-8", newline="\n")
    labels = path.with_name(LABEL_OUTPUT.name)
    labels.write_text(render_labels(), encoding="utf-8", newline="\n")
    print(f"Wrote {path} and {labels}")
    return 0
