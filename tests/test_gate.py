"""Unit tests for gate(check, claim)."""

from receipts import email_sent, gate, issue_created


def test_gate_admits_valid_email_sent_check():
    claim = email_sent("a@x.com", "Q4 report")
    check = {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": "a@x.com"},
            {"field": "subject", "is": "contains", "value": "Q4 report"},
        ],
    }
    res = gate(check, claim)
    assert res.admitted is True
    assert res.failed_cases == []
    assert res.error is None


def test_gate_admits_valid_issue_created_check():
    claim = issue_created("acme/app", "Crash", ["bug", "p1"])
    check = {
        "op": "exists",
        "collection": "issues",
        "scope": "became_true",
        "where": [
            {"field": "repo", "is": "eq", "value": "acme/app"},
            {"field": "title", "is": "contains", "value": "Crash"},
            {"field": "labels", "is": "contains", "value": "bug"},
            {"field": "labels", "is": "contains", "value": "p1"},
        ],
    }
    res = gate(check, claim)
    assert res.admitted is True
    assert res.failed_cases == []


def test_gate_rejects_invalid_check_with_error():
    claim = email_sent("a@x.com", "Q4 report")
    res = gate({"op": "unknown_op"}, claim)
    assert res.admitted is False
    assert res.failed_cases == ["invalid_check"]
    assert res.error is not None


def test_gate_reports_specific_failed_cases():
    claim = email_sent("a@x.com", "Q4 report")
    # Missing subject filter: fails wrong_subject and near_miss_pair
    check = {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": "a@x.com"},
        ],
    }
    res = gate(check, claim)
    assert res.admitted is False
    assert set(res.failed_cases) == {"wrong_subject", "near_miss_pair"}
