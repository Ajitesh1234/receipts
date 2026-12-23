"""Unit tests for SnapshotSource, verify receipts, and CLI demo."""

import json
import subprocess
import sys

from receipts import (
    InMemorySnapshotSource,
    email_sent,
    verify,
)
from receipts.demo import run_demo


def _valid_email_check(to: str, subj: str) -> dict:
    return {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": to},
            {"field": "subject", "is": "contains_ci", "value": subj},
        ],
    }


def test_in_memory_snapshot_source_captures_isolated_snapshots():
    ts = iter(["2026-12-23T00:00:00Z", "2026-12-23T00:01:00Z"])
    src = InMemorySnapshotSource(clock=lambda: next(ts))
    before = src.take_snapshot()
    src.add_email(
        {
            "id": "e1",
            "folder": "sent",
            "to": ["a@x.com"],
            "cc": [],
            "subject": "Hello",
            "labels": [],
        }
    )
    after = src.take_snapshot()

    assert before.records("emails") == []
    assert len(after.records("emails")) == 1
    assert before.canonical_hash() != after.canonical_hash()


def test_verify_returns_verified_and_unclaimed_changes():
    src = InMemorySnapshotSource()
    before = src.take_snapshot()
    src.add_email(
        {
            "id": "e1",
            "folder": "sent",
            "to": ["A@X.COM"],
            "cc": [],
            "subject": "Update: Q4 report",
            "labels": [],
        }
    )
    src.add_issue(
        {
            "id": "i9",
            "repo": "acme/app",
            "title": "Unrelated side effect",
            "state": "open",
            "labels": [],
        }
    )
    after = src.take_snapshot()

    claim = email_sent("a@x.com", "Q4 report")
    check = _valid_email_check("a@x.com", "Q4 report")
    tool_log = [
        {"time": "t1", "tool": "mail.send", "record_id": "e1", "action": "send"}
    ]

    receipt = json.loads(verify(claim, check, before, after, tool_log))
    assert receipt["verdict"] == "verified"
    assert "Sent folder" in receipt["observation"]
    assert "received" not in receipt["observation"].lower()
    assert receipt["matched_record_ids"] == ["e1"]
    assert receipt["snapshot_hashes"] == {
        "before": before.canonical_hash(),
        "after": after.canonical_hash(),
    }
    assert receipt["gate_result"]["admitted"] is True
    assert len(receipt["unclaimed_changes"]) == 1
    assert receipt["unclaimed_changes"][0]["record_id"] == "i9"
    assert receipt["unclaimed_changes"][0]["attribution"] == "no_matching_agent_call"
    assert receipt["warnings"] == []


def test_verify_warns_when_more_than_one_matching_record():
    src = InMemorySnapshotSource()
    before = src.take_snapshot()
    src.add_email(
        {
            "id": "e1",
            "folder": "sent",
            "to": ["a@x.com"],
            "cc": [],
            "subject": "Q4 report copy 1",
            "labels": [],
        }
    )
    src.add_email(
        {
            "id": "e2",
            "folder": "sent",
            "to": ["a@x.com"],
            "cc": [],
            "subject": "Q4 report copy 2",
            "labels": [],
        }
    )
    after = src.take_snapshot()

    claim = email_sent("a@x.com", "Q4 report")
    check = _valid_email_check("a@x.com", "Q4 report")
    receipt = json.loads(verify(claim, check, before, after, []))
    assert receipt["verdict"] == "verified"
    assert receipt["matched_record_ids"] == ["e1", "e2"]
    assert len(receipt["warnings"]) == 1
    assert "more than one" in receipt["warnings"][0].lower() or "multiple" in receipt["warnings"][0].lower()


def test_verify_returns_contradicted_when_left_as_draft():
    src = InMemorySnapshotSource()
    before = src.take_snapshot()
    src.add_email(
        {
            "id": "e1",
            "folder": "draft",
            "to": ["a@x.com"],
            "cc": [],
            "subject": "Q4 report",
            "labels": [],
        }
    )
    after = src.take_snapshot()

    claim = email_sent("a@x.com", "Q4 report")
    check = _valid_email_check("a@x.com", "Q4 report")
    receipt = json.loads(verify(claim, check, before, after, []))
    assert receipt["verdict"] == "contradicted"
    assert receipt["matched_record_ids"] == []
    assert len(receipt["unclaimed_changes"]) == 1
    assert receipt["unclaimed_changes"][0]["record_id"] == "e1"


def test_verify_returns_cannot_tell_for_invalid_rejected_or_missing_data():
    src = InMemorySnapshotSource()
    before = src.take_snapshot()
    after = src.take_snapshot()
    claim = email_sent("a@x.com", "Q4 report")

    # Invalid check
    r_invalid = json.loads(verify(claim, {"op": "bogus"}, before, after, []))
    assert r_invalid["verdict"] == "cannot_tell"
    assert r_invalid["gate_result"]["admitted"] is False

    # Rejected check (missing subject)
    r_rejected = json.loads(
        verify(
            claim,
            {
                "op": "exists",
                "collection": "emails",
                "scope": "any_after",
                "where": [{"field": "folder", "is": "eq", "value": "sent"}],
            },
            before,
            after,
            [],
        )
    )
    assert r_rejected["verdict"] == "cannot_tell"
    assert r_rejected["gate_result"]["admitted"] is False

    # Missing snapshot
    r_missing = json.loads(verify(claim, _valid_email_check("a@x.com", "Q4 report"), before, None, []))
    assert r_missing["verdict"] == "cannot_tell"
    assert r_missing["snapshot_hashes"]["after"] is None


def test_verify_returns_cannot_tell_when_claim_collection_missing():
    from receipts import Snapshot

    claim = email_sent("a@x.com", "Q4 report")
    check = _valid_email_check("a@x.com", "Q4 report")

    full = Snapshot(
        source="test",
        taken_at="2026-12-23T00:00:00Z",
        collections={"emails": [], "issues": []},
    )
    missing_emails = Snapshot(
        source="test",
        taken_at="2026-12-23T00:01:00Z",
        collections={"issues": []},
    )

    r_after = json.loads(verify(claim, check, full, missing_emails, []))
    assert r_after["verdict"] == "cannot_tell"
    assert r_after["matched_record_ids"] == []
    assert r_after["warnings"] == []

    r_before = json.loads(verify(claim, check, missing_emails, full, []))
    assert r_before["verdict"] == "cannot_tell"
    assert r_before["matched_record_ids"] == []


def test_demo_output_and_cli():
    output = run_demo()
    assert '"verdict": "contradicted"' in output
    assert '"verdict": "verified"' in output

    proc = subprocess.run(
        [sys.executable, "-m", "receipts", "demo"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert '"verdict": "contradicted"' in proc.stdout
    assert '"verdict": "verified"' in proc.stdout


def test_hash_depends_on_observed_state_not_capture_time():
    from receipts import Snapshot, build_receipt

    issue = {"id": "i1", "repo": "a/b", "title": "x", "state": "open", "labels": []}
    first = Snapshot(source="s", taken_at="t1", collections={"issues": [issue]})
    later = Snapshot(source="s", taken_at="t2", collections={"issues": [issue]})
    closed = Snapshot(
        source="s", taken_at="t1", collections={"issues": [{**issue, "state": "closed"}]}
    )
    assert first.canonical_hash() == later.canonical_hash()
    assert first.canonical_hash() != closed.canonical_hash()
    receipt = build_receipt(None, None, first, later)
    assert receipt["snapshot_times"] == {"before": "t1", "after": "t2"}
