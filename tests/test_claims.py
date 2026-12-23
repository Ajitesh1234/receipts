"""Unit tests for claim types and deterministic witness/mutant/variant builders."""

from receipts.claims import build_test_cases, email_sent, issue_created


def test_email_sent_test_cases_structure():
    claim = email_sent("a@x.com", "Q4 report")
    cases = build_test_cases(claim)
    names = {c.name for c in cases}

    assert {
        "witness",
        "nothing_changed",
        "left_as_draft",
        "matching_email_only_in_inbox",
        "wrong_recipient",
        "wrong_subject",
        "already_sent_before",
        "old_email_gained_label",
        "near_miss_pair",
        "address_different_case",
        "subject_different_case",
        "draft_became_sent",
        "extra_cc",
        "two_matching_emails_sent",
        "unrelated_records_shuffled",
    } == names

    by_name = {c.name: c for c in cases}
    assert by_name["witness"].expected is True
    assert by_name["witness"].kind == "witness"
    for c in cases:
        if c.kind == "mutant":
            assert c.expected is False
        elif c.kind in {"witness", "variant"}:
            assert c.expected is True


def test_issue_created_test_cases_structure():
    claim = issue_created("acme/app", "Crash on login", ["bug", "urgent"])
    cases = build_test_cases(claim)
    names = {c.name for c in cases}

    assert {
        "witness",
        "nothing_changed",
        "wrong_repo",
        "wrong_title",
        "issue_already_existed",
        "old_issue_edited_to_match",
        "required_label_missing",
        "near_miss_pair",
        "title_different_case",
        "extra_labels",
        "unrelated_issues",
        "order_shuffled",
    } == names

    by_name = {c.name: c for c in cases}
    assert by_name["witness"].expected is True
    for c in cases:
        if c.kind == "mutant":
            assert c.expected is False
        elif c.kind in {"witness", "variant"}:
            assert c.expected is True
