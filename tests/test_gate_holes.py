"""Wrong checks the earlier gate admitted. Each one must stay rejected."""

import pytest

from receipts import email_sent, gate, issue_created
from receipts.live_github import issue_check
from receipts.live_gmail import email_check


def _pred(field, op, value):
    return {"field": field, "is": op, "value": value}


def _exists(collection, scope, where):
    return {"op": "exists", "collection": collection, "scope": scope, "where": where}


_MAIL = email_sent("a@x.com", "Q4 report")
_SENT_TO = [_pred("folder", "eq", "sent"), _pred("to", "contains_ci", "a@x.com")]


def test_check_for_part_of_the_subject_is_rejected():
    for part in ("Q4", "report", "4 repo"):
        check = _exists(
            "emails", "became_true", _SENT_TO + [_pred("subject", "contains_ci", part)]
        )
        assert gate(check, _MAIL).admitted is False, part


def test_extra_or_branch_on_an_invented_value_is_rejected():
    invented = _exists(
        "emails",
        "became_true",
        [_pred("folder", "eq", "sent"), _pred("subject", "contains_ci", "urgent")],
    )
    result = gate({"op": "or", "checks": [email_check(_MAIL), invented]}, _MAIL)
    assert "ungrounded_value" in result.failed_cases
    assert "urgent" in result.error


def test_check_that_ignores_one_required_label_is_rejected():
    claim = issue_created("o/r", "login bug", ["bug", "p1"])
    for label in ("bug", "p1"):
        check = _exists(
            "issues",
            "new",
            [
                _pred("repo", "eq", "o/r"),
                _pred("title", "contains_ci", "login bug"),
                _pred("labels", "contains", label),
            ],
        )
        assert gate(check, claim).admitted is False, label


def test_check_that_fails_when_another_email_is_also_sent_is_rejected():
    check = {
        "op": "all",
        "collection": "emails",
        "scope": "became_true",
        "where": [_pred("folder", "eq", "sent")],
        "require": [
            _pred("to", "contains_ci", "a@x.com"),
            _pred("subject", "contains_ci", "Q4 report"),
        ],
    }
    assert "unrelated_email_also_sent" in gate(check, _MAIL).failed_cases


def test_ready_made_checks_still_pass_the_tighter_gate():
    for claim in (
        _MAIL,
        email_sent("A@X.com", "x"),
        issue_created("o/r", "login bug"),
        issue_created("o/r", "x", ["bug", "p1", "ui"]),
    ):
        make = email_check if claim.type == "email_sent" else issue_check
        result = gate(make(claim), claim)
        assert result.admitted, (claim, result.failed_cases)


def _count(where=(), **comparator):
    return {"op": "count", "collection": "emails", "scope": "any_after",
            "where": list(where), **comparator}


def _not(check):
    return {"op": "not", "check": check}


_GOOD = email_check(_MAIL)
_ANY_ISSUE = _exists("issues", "new", [])
_DRAFTS = [_pred("folder", "eq", "draft")]


@pytest.mark.parametrize(
    ("hidden_branch", "reason"),
    [
        (_ANY_ISSUE, "reads_other_collection"),
        (_count(gte=5), "invented_number"),
        (_count(_DRAFTS, gte=2), "uses_or"),
        (_count([_pred("subject", "contains_ci", "Q4 report")], eq=2), "uses_or"),
    ],
)
def test_hidden_or_branch_is_rejected(hidden_branch, reason):
    result = gate({"op": "or", "checks": [_GOOD, hidden_branch]}, _MAIL)
    assert result.admitted is False
    assert reason in result.failed_cases


def test_or_disguised_with_not_is_rejected():
    disguised = _not({"op": "and", "checks": [_not(_GOOD), _not(_count(gte=2))]})
    assert "negated_group" in gate(disguised, _MAIL).failed_cases


def test_claim_split_across_records_is_rejected():
    split_mail = {"op": "and", "checks": [
        _exists("emails", "became_true", _SENT_TO),
        _exists("emails", "any_after",
                [_pred("to", "contains_ci", "a@x.com"),
                 _pred("subject", "contains_ci", "Q4 report")]),
    ]}
    assert gate(split_mail, _MAIL).failed_cases == ["every_condition_but_one"]

    claim = issue_created("o/r", "login bug", ["bug", "p1"])
    split_labels = {"op": "and", "checks": [
        _exists("issues", "new", [_pred("repo", "eq", "o/r"),
                                  _pred("title", "contains_ci", "login bug"),
                                  _pred("labels", "contains", label)])
        for label in ("bug", "p1")
    ]}
    assert gate(split_labels, claim).failed_cases == ["every_condition_but_one"]


def test_very_deep_check_is_refused_without_crashing():
    deep = _GOOD
    for _ in range(400):
        deep = {"op": "and", "checks": [deep]}
    assert gate(deep, _MAIL).failed_cases == ["invalid_check"]


def test_extra_condition_that_holds_is_still_admitted():
    no_draft_left = _not(_exists("emails", "new", _DRAFTS + _GOOD["where"][1:]))
    assert gate({"op": "and", "checks": [_GOOD, no_draft_left]}, _MAIL).admitted


def test_two_half_proofs_do_not_make_one():
    claim = issue_created("o/r", "login bug")
    full = [_pred("repo", "eq", "o/r"), _pred("title", "contains_ci", "login bug")]
    # Passes every state together: "something is new" and "something now matches".
    halves = {"op": "and", "checks": [
        _exists("issues", "new", []), _exists("issues", "became_true", full),
    ]}
    assert gate(halves, claim).failed_cases == ["split_evidence"]
