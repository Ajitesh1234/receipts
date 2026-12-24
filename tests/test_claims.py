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
        "subject_truncated_end",
        "subject_truncated_start",
        "unrelated_email_also_sent",
        "empty_mailbox",
        "crowded_unrelated",
        "every_condition_but_one",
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
        "required_label_missing_2",
        "title_truncated_end",
        "title_truncated_start",
        "created_then_closed",
        "empty_repo",
        "crowded_unrelated",
        "every_condition_but_one",
    } == names

    by_name = {c.name: c for c in cases}
    assert by_name["witness"].expected is True
    for c in cases:
        if c.kind == "mutant":
            assert c.expected is False
        elif c.kind in {"witness", "variant"}:
            assert c.expected is True


def test_variants_use_varied_wording_around_claimed_text():
    em_claim = email_sent("a@x.com", "Q4 report")
    em_variants = [c for c in build_test_cases(em_claim) if c.kind == "variant"]
    em_subjects = {
        rec["subject"]
        for c in em_variants
        for rec in c.after.records("emails")
        if em_claim.subject_contains.casefold() in rec["subject"].casefold()
    }
    assert len(em_subjects) >= 4
    assert any(not s.startswith("Update: ") for s in em_subjects)

    is_claim = issue_created("acme/app", "Crash on login", ["bug", "urgent"])
    is_variants = [c for c in build_test_cases(is_claim) if c.kind == "variant"]
    is_titles = {
        rec["title"]
        for c in is_variants
        for rec in c.after.records("issues")
        if is_claim.title_contains.casefold() in rec["title"].casefold()
    }
    assert len(is_titles) >= 3
    assert any(not t.startswith("Task: ") for t in is_titles)
