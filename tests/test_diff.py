"""Unit tests for diff, tool-log attribution, and unclaimed change detection."""

from receipts import Snapshot
from receipts.diff import annotate_changes, diff, find_unclaimed_changes


def _snap(*, emails=None, issues=None):
    return Snapshot(
        source="test",
        taken_at="2026-12-23T00:00:00Z",
        collections={"emails": emails or [], "issues": issues or []},
    )


def test_diff_lists_added_removed_and_changed():
    before = _snap(
        emails=[
            {"id": "e1", "folder": "draft", "to": ["a@x.com"], "cc": [], "subject": "Hi", "labels": []},
            {"id": "e2", "folder": "inbox", "to": ["me@x.com"], "cc": [], "subject": "Del", "labels": []},
            {"id": "e3", "folder": "inbox", "to": ["me@x.com"], "cc": [], "subject": "Keep", "labels": []},
        ]
    )
    after = _snap(
        emails=[
            {"id": "e1", "folder": "sent", "to": ["a@x.com"], "cc": [], "subject": "Hi", "labels": []},
            {"id": "e3", "folder": "inbox", "to": ["me@x.com"], "cc": [], "subject": "Keep", "labels": []},
            {"id": "e4", "folder": "sent", "to": ["b@x.com"], "cc": [], "subject": "Extra", "labels": []},
        ]
    )

    d = diff(before, after)
    assert [c.record_id for c in d.added] == ["e4"]
    assert [c.record_id for c in d.removed] == ["e2"]
    assert [c.record_id for c in d.changed] == ["e1"]
    assert d.changed[0].changed_fields == ("folder",)


def test_tool_log_attribution_and_unclaimed_changes():
    before = _snap(
        emails=[
            {"id": "e1", "folder": "draft", "to": ["a@x.com"], "cc": [], "subject": "Hi", "labels": []},
            {"id": "e2", "folder": "inbox", "to": ["me@x.com"], "cc": [], "subject": "Old", "labels": []},
        ]
    )
    after = _snap(
        emails=[
            {"id": "e1", "folder": "sent", "to": ["a@x.com"], "cc": [], "subject": "Hi", "labels": []},
        ],
        issues=[
            {"id": "i1", "repo": "acme/app", "title": "Side effect", "state": "open", "labels": []},
        ],
    )
    tool_log = [
        {"time": "2026-12-23T00:00:10Z", "tool": "mail.send", "record_id": "e1", "action": "send"},
        {"time": "2026-12-23T00:00:20Z", "tool": "mail.delete", "record_id": "e2", "action": "delete"},
    ]

    annotated = annotate_changes(diff(before, after), tool_log, accounted_records=[("emails", "e1")])
    by_key = {(a.change.collection, a.change.record_id): a for a in annotated}

    assert by_key[("emails", "e1")].attribution == "matches_agent_call"
    assert by_key[("emails", "e1")].unclaimed is False

    assert by_key[("emails", "e2")].attribution == "matches_agent_call"
    assert by_key[("emails", "e2")].unclaimed is True

    assert by_key[("issues", "i1")].attribution == "no_matching_agent_call"
    assert by_key[("issues", "i1")].unclaimed is True

    unclaimed = find_unclaimed_changes(before, after, tool_log, accounted_records=[("emails", "e1")])
    assert {(u.change.collection, u.change.record_id) for u in unclaimed} == {
        ("emails", "e2"),
        ("issues", "i1"),
    }


def test_accounted_collection_scoped_avoids_id_collision():
    before = _snap()
    after = _snap(
        emails=[{"id": "1", "folder": "sent", "to": ["a@x.com"], "cc": [], "subject": "Hi", "labels": []}],
        issues=[{"id": "1", "repo": "acme/app", "title": "Side", "state": "open", "labels": []}],
    )
    unclaimed = find_unclaimed_changes(before, after, tool_log=[], accounted_records=[("emails", "1")])
    assert len(unclaimed) == 1
    assert unclaimed[0].change.collection == "issues"
    assert unclaimed[0].change.record_id == "1"
