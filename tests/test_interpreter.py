"""Unit tests for Snapshot and the check rule interpreter."""

import pytest

from receipts import CheckError, Snapshot, evaluate, evaluate_check


def _snap(*, emails=None, issues=None, source="test", taken_at="2026-12-23T00:00:00Z"):
    return Snapshot(
        source=source,
        taken_at=taken_at,
        collections={
            "emails": emails or [],
            "issues": issues or [],
        },
    )


def test_snapshot_rejects_duplicate_ids():
    with pytest.raises(ValueError, match="duplicate id"):
        _snap(
            emails=[
                {"id": "e1", "folder": "draft", "to": [], "cc": [], "subject": "a", "labels": []},
                {"id": "e1", "folder": "sent", "to": [], "cc": [], "subject": "b", "labels": []},
            ]
        )


def test_snapshot_rejects_unknown_field_and_collection():
    with pytest.raises(ValueError, match="unknown fields"):
        _snap(emails=[{"id": "e1", "bogus": 1}])
    with pytest.raises(ValueError, match="Unknown collection"):
        Snapshot(source="test", taken_at="2026-12-23T00:00:00Z", collections={"notes": []})


def test_snapshot_does_not_fill_missing_collection_with_empty_list():
    snap = Snapshot(
        source="test",
        taken_at="2026-12-23T00:00:00Z",
        collections={"issues": []},
    )
    assert "emails" not in snap.collections
    assert "emails" not in snap.to_dict()
    with pytest.raises(KeyError, match="emails"):
        snap.records("emails")


def test_exists_scopes_and_contains_ci():
    before = _snap(
        emails=[
            {"id": "e_old", "folder": "sent", "to": ["old@x.com"], "cc": [], "subject": "Old", "labels": []},
            {"id": "e_draft", "folder": "draft", "to": ["A@X.COM"], "cc": [], "subject": "Hi", "labels": []},
        ]
    )
    after = _snap(
        emails=[
            {"id": "e_old", "folder": "sent", "to": ["old@x.com"], "cc": [], "subject": "Old", "labels": []},
            {"id": "e_draft", "folder": "sent", "to": ["A@X.COM"], "cc": [], "subject": "Hi", "labels": []},
        ]
    )

    check_became = {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": "a@x.com"},
        ],
    }
    res = evaluate_check(check_became, before, after)
    assert res.passed is True
    assert res.matched_ids == ["e_draft"]

    check_new = {**check_became, "scope": "new"}
    assert evaluate(check_new, before, after) is False

    check_old_any = {
        "op": "exists",
        "collection": "emails",
        "scope": "any_after",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": "old@x.com"},
        ],
    }
    assert evaluate(check_old_any, before, after) is True


def test_count_and_boolean_ops():
    before = _snap()
    after = _snap(
        issues=[
            {"id": "i1", "repo": "acme/app", "title": "Fix bug", "state": "open", "labels": ["bug"]},
            {"id": "i2", "repo": "acme/app", "title": "Add test", "state": "open", "labels": ["test"]},
        ]
    )

    assert evaluate(
        {"op": "count", "collection": "issues", "scope": "new", "where": [], "eq": 2},
        before,
        after,
    )
    assert evaluate(
        {"op": "count", "collection": "issues", "scope": "new", "where": [], "gte": 2},
        before,
        after,
    )
    assert not evaluate(
        {"op": "count", "collection": "issues", "scope": "new", "where": [], "lte": 1},
        before,
        after,
    )
    assert evaluate(
        {
            "op": "and",
            "checks": [
                {"op": "exists", "collection": "issues", "scope": "new", "where": [{"field": "labels", "is": "contains", "value": "bug"}]},
                {"op": "not", "check": {"op": "exists", "collection": "emails", "scope": "any_after", "where": []}},
            ],
        },
        before,
        after,
    )
    assert evaluate(
        {
            "op": "or",
            "checks": [
                {"op": "exists", "collection": "emails", "scope": "new", "where": []},
                {"op": "exists", "collection": "issues", "scope": "new", "where": [{"field": "title", "is": "contains_ci", "value": "BUG"}]},
            ],
        },
        before,
        after,
    )


def test_all_operator_returns_false_when_nothing_matches_where():
    before = _snap()
    after = _snap(
        issues=[
            {"id": "i1", "repo": "acme/app", "title": "Other", "state": "open", "labels": ["docs"]},
        ]
    )
    check = {
        "op": "all",
        "collection": "issues",
        "scope": "new",
        "where": [{"field": "repo", "is": "eq", "value": "other/repo"}],
        "require": [{"field": "state", "is": "eq", "value": "open"}],
    }
    assert evaluate(check, before, after) is False


@pytest.mark.parametrize(
    "bad_check",
    [
        "not a dict",
        {"op": "bogus"},
        {"op": "exists", "collection": "unknown", "scope": "new", "where": []},
        {"op": "exists", "collection": "emails", "scope": "future", "where": []},
        {"op": "exists", "collection": "emails", "scope": "new", "where": [], "extra": 1},
        {"op": "exists", "collection": "emails", "scope": "new", "where": [{"field": "nope", "is": "eq", "value": "x"}]},
        {"op": "exists", "collection": "emails", "scope": "new", "where": [{"field": "subject", "is": "regex", "value": "x"}]},
        {"op": "exists", "collection": "emails", "scope": "new", "where": [{"field": "subject", "is": "eq", "value": "x", "extra": 1}]},
        {"op": "count", "collection": "emails", "scope": "new", "where": []},
        {"op": "count", "collection": "emails", "scope": "new", "where": [], "eq": 1, "gte": 1},
        {"op": "count", "collection": "emails", "scope": "new", "where": [], "eq": True},
        {"op": "and", "checks": []},
        {"op": "or", "checks": []},
        {"op": "not", "check": {"op": "and", "checks": []}},
        {"op": "all", "collection": "emails", "scope": "new", "where": [], "require": []},
    ],
)
def test_invalid_checks_raise_check_error(bad_check):
    before = _snap()
    after = _snap()
    with pytest.raises(CheckError):
        evaluate(bad_check, before, after)
