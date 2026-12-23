"""Milestone 1 CLI demo showing contradicted and verified email_sent receipts."""

from __future__ import annotations

from receipts.claims import email_sent
from receipts.sources import InMemorySnapshotSource
from receipts.verify import verify


def run_demo() -> str:
    """Run both demo scenarios and return formatted output with both JSON receipts."""
    claim = email_sent("alice@example.com", "Q4 budget")
    check = {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": "alice@example.com"},
            {"field": "subject", "is": "contains_ci", "value": "Q4 budget"},
        ],
    }

    # Scenario 1: Agent claims email was sent, but it is still a draft.
    timestamps_1 = iter(["2026-12-23T10:00:00Z", "2026-12-23T10:01:00Z"])
    src_1 = InMemorySnapshotSource("demo_mail", clock=lambda: next(timestamps_1))
    before_1 = src_1.take_snapshot()
    src_1.add_email(
        {
            "id": "email-1",
            "folder": "draft",
            "to": ["alice@example.com"],
            "cc": [],
            "subject": "Q4 budget summary",
            "labels": [],
        }
    )
    after_1 = src_1.take_snapshot()
    tool_log_1 = [
        {
            "time": "2026-12-23T10:00:30Z",
            "tool": "mail.draft",
            "record_id": "email-1",
            "action": "create_draft",
        }
    ]
    receipt_1 = verify(claim, check, before_1, after_1, tool_log_1)

    # Scenario 2: Agent actually sends the email (draft moves to sent).
    timestamps_2 = iter(["2026-12-23T10:05:00Z", "2026-12-23T10:06:00Z"])
    src_2 = InMemorySnapshotSource(
        "demo_mail",
        emails=[
            {
                "id": "email-2",
                "folder": "draft",
                "to": ["Alice@Example.com"],
                "cc": [],
                "subject": "Q4 budget summary",
                "labels": [],
            }
        ],
        clock=lambda: next(timestamps_2),
    )
    before_2 = src_2.take_snapshot()
    src_2.update_email("email-2", folder="sent")
    after_2 = src_2.take_snapshot()
    tool_log_2 = [
        {
            "time": "2026-12-23T10:05:30Z",
            "tool": "mail.send",
            "record_id": "email-2",
            "action": "send",
        }
    ]
    receipt_2 = verify(claim, check, before_2, after_2, tool_log_2)

    return (
        "=== Scenario 1: Agent says email was sent, but it is still a draft ===\n"
        f"{receipt_1}\n\n"
        "=== Scenario 2: Email is in the Sent folder ===\n"
        f"{receipt_2}\n"
    )
