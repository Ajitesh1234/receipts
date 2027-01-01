"""Live check: was an email really sent from the connected test account?"""

from __future__ import annotations

import json
from typing import Callable

from receipts.claims import EmailSentClaim, email_sent
from receipts.composio_client import ComposioToolClient, ToolClient
from receipts.gmail_source import GmailSnapshotSource
from receipts.settle import read_until
from receipts.verify import build_receipt


def email_check(claim: EmailSentClaim) -> dict[str, object]:
    """Ready-made check for email_sent. It still has to pass the gate."""
    return {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": claim.to},
            {"field": "subject", "is": "contains_ci", "value": claim.subject_contains},
        ],
    }


def run_live_gmail(
    to: str,
    subject: str,
    *,
    client: ToolClient | None = None,
    wait: Callable[[str], object] = input,
    out: Callable[[str], object] = print,
) -> int:
    """Snapshot, wait for the user to act in Gmail, snapshot again, report."""
    if not to.strip() or not subject.strip():
        out("--to and --subject must not be empty")
        return 2
    try:
        client = client or ComposioToolClient.from_env()
    except Exception as exc:
        out(f"Could not start: {exc}")
        return 2

    source = GmailSnapshotSource(client)
    before = source.take_snapshot()
    if not before.has_collection("emails"):
        out(f"Could not read mail: {source.last_error}")
        return 2

    out(f"Read {len(before.records('emails'))} sent/draft message(s).")
    wait("Now send the email (or only save a draft), wait 10 seconds, then press Enter... ")

    claim = email_sent(to.strip(), subject.strip())
    after = read_until(
        source.take_snapshot,
        lambda now: build_receipt(claim, email_check(claim), before, now)["verdict"]
        == "verified",
        (20,), out)
    receipt = build_receipt(claim, email_check(claim), before, after)
    out(json.dumps(receipt, indent=2))
    return 0
