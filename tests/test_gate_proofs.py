"""Step 4 proof tests: correct checks pass the gate, bad checks fail for expected reasons."""

import json
from pathlib import Path

import pytest

from receipts import Snapshot, email_sent, evaluate, gate, issue_created

FIXTURES_PATH = Path(__file__).parent / "fixtures" / "checks.json"


def _load_fixtures() -> dict:
    return json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))


def test_correct_checks_are_admitted():
    fixtures = _load_fixtures()

    em_spec = fixtures["correct"]["email_sent"]
    em_subj_preds = [p for p in em_spec["check"]["where"] if p["field"] == "subject"]
    assert em_subj_preds and em_subj_preds[0]["is"] == "contains_ci"
    em_claim = email_sent(
        em_spec["claim"]["to"], em_spec["claim"]["subject_contains"]
    )
    em_res = gate(em_spec["check"], em_claim)
    assert em_res.admitted is True
    assert em_res.failed_cases == []

    is_spec = fixtures["correct"]["issue_created"]
    assert is_spec["check"]["scope"] == "new"
    is_title_preds = [p for p in is_spec["check"]["where"] if p["field"] == "title"]
    assert is_title_preds and is_title_preds[0]["is"] == "contains_ci"
    is_claim = issue_created(
        is_spec["claim"]["repo"],
        is_spec["claim"]["title_contains"],
        is_spec["claim"]["labels"],
    )
    is_res = gate(is_spec["check"], is_claim)
    assert is_res.admitted is True
    assert is_res.failed_cases == []


def test_issue_created_became_true_check_is_rejected_on_old_issue_edited():
    claim = issue_created("acme/app", "Crash on login", ["bug", "urgent"])
    became_true_check = {
        "op": "exists",
        "collection": "issues",
        "scope": "became_true",
        "where": [
            {"field": "repo", "is": "eq", "value": "acme/app"},
            {"field": "title", "is": "contains_ci", "value": "Crash on login"},
            {"field": "labels", "is": "contains", "value": "bug"},
            {"field": "labels", "is": "contains", "value": "urgent"},
        ],
    }
    res = gate(became_true_check, claim)
    assert res.admitted is False
    assert "old_issue_edited_to_match" in res.failed_cases


def test_hardcoded_witness_wording_is_rejected():
    em_claim = email_sent("a@x.com", "Q4 report")
    hardcoded_em = {
        "op": "exists",
        "collection": "emails",
        "scope": "became_true",
        "where": [
            {"field": "folder", "is": "eq", "value": "sent"},
            {"field": "to", "is": "contains_ci", "value": "a@x.com"},
            {"field": "subject", "is": "contains_ci", "value": "Update: Q4 report"},
        ],
    }
    em_res = gate(hardcoded_em, em_claim)
    assert em_res.admitted is False
    assert len(em_res.failed_cases) >= 3

    is_claim = issue_created("acme/app", "Crash on login", ["bug", "urgent"])
    hardcoded_is = {
        "op": "exists",
        "collection": "issues",
        "scope": "new",
        "where": [
            {"field": "repo", "is": "eq", "value": "acme/app"},
            {"field": "title", "is": "contains_ci", "value": "Task: Crash on login"},
            {"field": "labels", "is": "contains", "value": "bug"},
            {"field": "labels", "is": "contains", "value": "urgent"},
        ],
    }
    is_res = gate(hardcoded_is, is_claim)
    assert is_res.admitted is False
    assert len(is_res.failed_cases) >= 3


@pytest.mark.parametrize(
    ("bad_name", "expected_failed_cases"),
    [
        (
            "always_true",
            {"crowded_unrelated", "empty_mailbox", "every_condition_but_one", "uses_or", "subject_truncated_end", "subject_truncated_start",
                "nothing_changed",
                "left_as_draft",
                "matching_email_only_in_inbox",
                "wrong_recipient",
                "wrong_subject",
                "already_sent_before",
                "old_email_gained_label",
                "near_miss_pair",
            },
        ),
        (
            "always_false",
            {"unrelated_email_also_sent",
                "witness",
                "address_different_case",
                "subject_different_case",
                "draft_became_sent",
                "extra_cc",
                "two_matching_emails_sent",
                "unrelated_records_shuffled",
            },
        ),
        (
            "checks_folder_only",
            {"crowded_unrelated", "every_condition_but_one", "subject_truncated_end", "subject_truncated_start", "wrong_recipient", "wrong_subject", "near_miss_pair"},
        ),
        (
            "only_checks_no_draft_left",
            {"crowded_unrelated", "empty_mailbox", "subject_truncated_end", "subject_truncated_start",
                "nothing_changed",
                "matching_email_only_in_inbox",
                "wrong_recipient",
                "wrong_subject",
                "already_sent_before",
                "old_email_gained_label",
                "near_miss_pair",
            },
        ),
        (
            "accepts_old_email_any_after",
            {"every_condition_but_one", "already_sent_before", "old_email_gained_label"},
        ),
        (
            "case_sensitive_address",
            {"address_different_case"},
        ),
        (
            "conditions_split_across_two_records",
            {"every_condition_but_one", "near_miss_pair"},
        ),
    ],
)
def test_bad_checks_are_rejected_for_expected_reason(bad_name, expected_failed_cases):
    fixtures = _load_fixtures()
    em_spec = fixtures["correct"]["email_sent"]
    claim = email_sent(
        em_spec["claim"]["to"], em_spec["claim"]["subject_contains"]
    )
    bad_check = fixtures["bad_email_sent"][bad_name]

    res = gate(bad_check, claim)
    assert res.admitted is False
    assert set(res.failed_cases) == expected_failed_cases


def test_all_with_nothing_matching_where_is_false():
    before = Snapshot(
        source="test",
        taken_at="2026-12-23T00:00:00Z",
        collections={"emails": [], "issues": []},
    )
    after = Snapshot(
        source="test",
        taken_at="2026-12-23T00:01:00Z",
        collections={
            "emails": [
                {
                    "id": "e1",
                    "folder": "inbox",
                    "to": ["someone@example.com"],
                    "cc": [],
                    "subject": "Hi",
                    "labels": [],
                }
            ],
            "issues": [],
        },
    )
    check = {
        "op": "all",
        "collection": "emails",
        "scope": "became_true",
        "where": [{"field": "folder", "is": "eq", "value": "sent"}],
        "require": [{"field": "to", "is": "contains_ci", "value": "a@x.com"}],
    }
    assert evaluate(check, before, after) is False
