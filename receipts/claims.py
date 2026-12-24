"""Structured claim types and deterministic (before, after) test-state builders."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Sequence, Union

from receipts.snapshot import Snapshot

_TS_BEFORE = "2026-12-23T00:00:00Z"
_TS_AFTER = "2026-12-23T00:01:00Z"


@dataclass(frozen=True)
class EmailSentClaim:
    """Claim that an email to `to` with `subject_contains` in subject was sent."""

    to: str
    subject_contains: str
    type: str = "email_sent"

    def to_dict(self) -> dict[str, object]:
        return {
            "type": self.type,
            "to": self.to,
            "subject_contains": self.subject_contains,
        }


@dataclass(frozen=True)
class IssueCreatedClaim:
    """Claim that an issue in `repo` with `title_contains` and `labels` was created."""

    repo: str
    title_contains: str
    labels: tuple[str, ...]
    type: str = "issue_created"

    def to_dict(self) -> dict[str, object]:
        return {
            "type": self.type,
            "repo": self.repo,
            "title_contains": self.title_contains,
            "labels": list(self.labels),
        }


Claim = Union[EmailSentClaim, IssueCreatedClaim]


def email_sent(to: str, subject_contains: str) -> EmailSentClaim:
    """Create an EmailSentClaim."""
    return EmailSentClaim(to=to, subject_contains=subject_contains)


def issue_created(
    repo: str, title_contains: str, labels: Sequence[str] = ()
) -> IssueCreatedClaim:
    """Create an IssueCreatedClaim."""
    return IssueCreatedClaim(repo=repo, title_contains=title_contains, labels=tuple(labels))


@dataclass(frozen=True)
class TestCase:
    """A single witness, mutant, or variant (before, after) pair for a claim."""

    name: str
    kind: Literal["witness", "mutant", "variant"]
    expected: bool
    before: Snapshot
    after: Snapshot


def _snap(
    taken_at: str,
    *,
    emails: list[dict[str, object]] | None = None,
    issues: list[dict[str, object]] | None = None,
) -> Snapshot:
    return Snapshot(
        source="synthetic",
        taken_at=taken_at,
        collections={"emails": emails or [], "issues": issues or []},
    )


def _different_email(target: str) -> str:
    candidate = "wrong-recipient@example.invalid"
    if target.casefold() == candidate.casefold():
        return "other-recipient@example.invalid"
    return candidate


def _different_text(forbidden: str, primary: str, fallback: str) -> str:
    if forbidden and forbidden.casefold() in primary.casefold():
        return fallback
    return primary


def _email_record(
    rec_id: str,
    *,
    folder: str,
    to: list[str],
    subject: str,
    cc: list[str] | None = None,
    labels: list[str] | None = None,
) -> dict[str, object]:
    return {
        "id": rec_id,
        "folder": folder,
        "to": to,
        "cc": cc or [],
        "subject": subject,
        "labels": labels or [],
    }


def _issue_record(
    rec_id: str,
    *,
    repo: str,
    title: str,
    state: str = "open",
    labels: list[str] | None = None,
) -> dict[str, object]:
    return {
        "id": rec_id,
        "repo": repo,
        "title": title,
        "state": state,
        "labels": labels or [],
    }


def _build_email_sent_cases(claim: EmailSentClaim) -> list[TestCase]:
    matching_subj = f"Update: {claim.subject_contains}"
    wrong_to = _different_email(claim.to)
    wrong_subj = _different_text(
        claim.subject_contains, "Completely unrelated memo", "Zebra quarterly notes"
    )
    unrelated_inbox = _email_record(
        "e_unrelated_1",
        folder="inbox",
        to=["me@example.invalid"],
        subject="Welcome",
    )
    unrelated_sent = _email_record(
        "e_unrelated_2",
        folder="sent",
        to=["team@example.invalid"],
        subject="Standup notes",
    )
    witness_email = _email_record(
        "e1", folder="sent", to=[claim.to], subject=matching_subj
    )

    cases: list[TestCase] = [
        TestCase(
            name="witness",
            kind="witness",
            expected=True,
            before=_snap(_TS_BEFORE, emails=[unrelated_inbox]),
            after=_snap(_TS_AFTER, emails=[unrelated_inbox, witness_email]),
        ),
        TestCase(
            name="nothing_changed",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, emails=[unrelated_inbox]),
            after=_snap(_TS_AFTER, emails=[unrelated_inbox]),
        ),
        TestCase(
            name="left_as_draft",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, emails=[unrelated_inbox]),
            after=_snap(
                _TS_AFTER,
                emails=[
                    unrelated_inbox,
                    _email_record(
                        "e1", folder="draft", to=[claim.to], subject=matching_subj
                    ),
                ],
            ),
        ),
        TestCase(
            name="matching_email_only_in_inbox",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, emails=[unrelated_inbox]),
            after=_snap(
                _TS_AFTER,
                emails=[
                    unrelated_inbox,
                    _email_record(
                        "e1", folder="inbox", to=[claim.to], subject=matching_subj
                    ),
                ],
            ),
        ),
        TestCase(
            name="wrong_recipient",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1", folder="sent", to=[wrong_to], subject=matching_subj
                    )
                ],
            ),
        ),
        TestCase(
            name="wrong_subject",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1", folder="sent", to=[claim.to], subject=wrong_subj
                    )
                ],
            ),
        ),
        TestCase(
            name="already_sent_before",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, emails=[witness_email]),
            after=_snap(_TS_AFTER, emails=[witness_email]),
        ),
        TestCase(
            name="old_email_gained_label",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, emails=[witness_email]),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to],
                        subject=matching_subj,
                        labels=["archived"],
                    )
                ],
            ),
        ),
        TestCase(
            name="near_miss_pair",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1", folder="sent", to=[wrong_to], subject=matching_subj
                    ),
                    _email_record(
                        "e2", folder="sent", to=[claim.to], subject=wrong_subj
                    ),
                ],
            ),
        ),
        TestCase(
            name="address_different_case",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to.swapcase()],
                        subject=f"Fwd: {claim.subject_contains} notes",
                    )
                ],
            ),
        ),
        TestCase(
            name="subject_different_case",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to],
                        subject=f"FYI - {claim.subject_contains.swapcase()}!",
                    )
                ],
            ),
        ),
        TestCase(
            name="draft_became_sent",
            kind="variant",
            expected=True,
            before=_snap(
                _TS_BEFORE,
                emails=[
                    _email_record(
                        "e1",
                        folder="draft",
                        to=[claim.to],
                        subject=f"Re: {claim.subject_contains} draft",
                    )
                ],
            ),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to],
                        subject=f"Re: {claim.subject_contains} draft",
                    )
                ],
            ),
        ),
        TestCase(
            name="extra_cc",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to],
                        cc=["cc-observer@example.invalid"],
                        subject=f"Please review: {claim.subject_contains}",
                    )
                ],
            ),
        ),
        TestCase(
            name="two_matching_emails_sent",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to],
                        subject=f"Summary: {claim.subject_contains}",
                    ),
                    _email_record(
                        "e2",
                        folder="sent",
                        to=[claim.to],
                        subject=f"Follow-up on {claim.subject_contains}",
                    ),
                ],
            ),
        ),
        TestCase(
            name="unrelated_records_shuffled",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE, emails=[unrelated_inbox, unrelated_sent]),
            after=_snap(
                _TS_AFTER,
                emails=[
                    unrelated_sent,
                    _email_record(
                        "e1",
                        folder="sent",
                        to=[claim.to],
                        subject=f"{claim.subject_contains} (final)",
                    ),
                    _email_record(
                        "e_unrelated_3",
                        folder="draft",
                        to=["someone@example.invalid"],
                        subject="Unrelated draft",
                    ),
                    unrelated_inbox,
                ],
            ),
        ),
    ]
    # A check for only part of the claimed subject must fail. Every shorter
    # substring of the claim is inside one of these two.
    for name, part in (
        ("subject_truncated_end", claim.subject_contains[:-1]),
        ("subject_truncated_start", claim.subject_contains[1:]),
    ):
        near = _email_record("e1", folder="sent", to=[claim.to], subject=part)
        cases.append(
            TestCase(
                name=name,
                kind="mutant",
                expected=False,
                before=_snap(_TS_BEFORE),
                after=_snap(_TS_AFTER, emails=[near]),
            )
        )
    other = [
        _email_record(f"o_{folder}_{n}", folder=folder, to=[wrong_to], subject=wrong_subj)
        for folder in ("sent", "draft", "inbox")
        for n in (1, 2)
    ]
    newly = [
        _email_record(f"n_{folder}", folder=folder, to=[wrong_to], subject=wrong_subj)
        for folder in ("sent", "draft")
    ]
    old_match = _email_record("e_old", folder="sent", to=[claim.to], subject=matching_subj)
    # Three records that each miss one condition, plus an old email that is only
    # missing newness. A check that collects its conditions from different
    # records passes here.
    almost = [
        _email_record("a1", folder="draft", to=[claim.to], subject=matching_subj),
        _email_record("a2", folder="sent", to=[wrong_to], subject=matching_subj),
        _email_record("a3", folder="sent", to=[claim.to], subject=wrong_subj),
    ]
    for name, before, after in (
        ("empty_mailbox", [], []),
        ("crowded_unrelated", other, other + newly),
        ("every_condition_but_one", [old_match], [old_match, *almost]),
    ):
        cases.append(
            TestCase(
                name=name,
                kind="mutant",
                expected=False,
                before=_snap(_TS_BEFORE, emails=before),
                after=_snap(_TS_AFTER, emails=after),
            )
        )
    cases.append(
        TestCase(
            name="unrelated_email_also_sent",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                emails=[
                    witness_email,
                    _email_record(
                        "e2", folder="sent", to=[wrong_to], subject=wrong_subj
                    ),
                ],
            ),
        )
    )
    return cases


def _build_issue_created_cases(claim: IssueCreatedClaim) -> list[TestCase]:
    matching_title = f"Task: {claim.title_contains}"
    wrong_repo = _different_text(claim.repo, "other/unrelated-repo", "alt/repo-two")
    wrong_title = _different_text(
        claim.title_contains, "Unrelated maintenance item", "Zebra cleanup"
    )
    req_labels = list(claim.labels)
    unrelated_1 = _issue_record(
        "i_unrelated_1", repo="other/repo", title="Old issue", labels=["docs"]
    )
    unrelated_2 = _issue_record(
        "i_unrelated_2", repo=claim.repo, title=wrong_title, labels=["chore"]
    )
    witness_issue = _issue_record(
        "i1", repo=claim.repo, title=matching_title, labels=req_labels
    )

    near_miss_issues = [
        _issue_record(
            "i1", repo=wrong_repo, title=matching_title, labels=req_labels
        ),
        _issue_record(
            "i2", repo=claim.repo, title=wrong_title, labels=req_labels
        ),
    ]
    if req_labels:
        near_miss_issues.append(
            _issue_record(
                "i3", repo=claim.repo, title=matching_title, labels=req_labels[1:]
            )
        )

    cases: list[TestCase] = [
        TestCase(
            name="witness",
            kind="witness",
            expected=True,
            before=_snap(_TS_BEFORE, issues=[unrelated_1]),
            after=_snap(_TS_AFTER, issues=[unrelated_1, witness_issue]),
        ),
        TestCase(
            name="nothing_changed",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, issues=[unrelated_1]),
            after=_snap(_TS_AFTER, issues=[unrelated_1]),
        ),
        TestCase(
            name="wrong_repo",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                issues=[
                    _issue_record(
                        "i1", repo=wrong_repo, title=matching_title, labels=req_labels
                    )
                ],
            ),
        ),
        TestCase(
            name="wrong_title",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE),
            after=_snap(
                _TS_AFTER,
                issues=[
                    _issue_record(
                        "i1", repo=claim.repo, title=wrong_title, labels=req_labels
                    )
                ],
            ),
        ),
        TestCase(
            name="issue_already_existed",
            kind="mutant",
            expected=False,
            before=_snap(_TS_BEFORE, issues=[witness_issue]),
            after=_snap(_TS_AFTER, issues=[witness_issue]),
        ),
        TestCase(
            name="old_issue_edited_to_match",
            kind="mutant",
            expected=False,
            before=_snap(
                _TS_BEFORE,
                issues=[
                    _issue_record(
                        "i1",
                        repo=claim.repo,
                        title=wrong_title,
                        labels=[],
                    )
                ],
            ),
            after=_snap(_TS_AFTER, issues=[witness_issue]),
        ),
    ]

    for index, _label in enumerate(req_labels):
        cases.append(
            TestCase(
                name="required_label_missing" + (f"_{index + 1}" if index else ""),
                kind="mutant",
                expected=False,
                before=_snap(_TS_BEFORE),
                after=_snap(
                    _TS_AFTER,
                    issues=[
                        _issue_record(
                            "i1",
                            repo=claim.repo,
                            title=matching_title,
                            labels=[x for x in req_labels if x != req_labels[index]],
                        )
                    ],
                ),
            )
        )

    cases.extend(
        [
            TestCase(
                name="near_miss_pair",
                kind="mutant",
                expected=False,
                before=_snap(_TS_BEFORE),
                after=_snap(_TS_AFTER, issues=near_miss_issues),
            ),
            TestCase(
                name="title_different_case",
                kind="variant",
                expected=True,
                before=_snap(_TS_BEFORE),
                after=_snap(
                    _TS_AFTER,
                    issues=[
                        _issue_record(
                            "i1",
                            repo=claim.repo,
                            title=f"Bug: {claim.title_contains.swapcase()} (repro)",
                            labels=req_labels,
                        )
                    ],
                ),
            ),
            TestCase(
                name="extra_labels",
                kind="variant",
                expected=True,
                before=_snap(_TS_BEFORE),
                after=_snap(
                    _TS_AFTER,
                    issues=[
                        _issue_record(
                            "i1",
                            repo=claim.repo,
                            title=f"Fix needed - {claim.title_contains}",
                            labels=[*req_labels, "extra-triage", "v1"],
                        )
                    ],
                ),
            ),
            TestCase(
                name="unrelated_issues",
                kind="variant",
                expected=True,
                before=_snap(_TS_BEFORE, issues=[unrelated_1]),
                after=_snap(
                    _TS_AFTER,
                    issues=[
                        unrelated_1,
                        unrelated_2,
                        _issue_record(
                            "i1",
                            repo=claim.repo,
                            title=f"Follow-up: {claim.title_contains}",
                            labels=req_labels,
                        ),
                    ],
                ),
            ),
            TestCase(
                name="order_shuffled",
                kind="variant",
                expected=True,
                before=_snap(_TS_BEFORE, issues=[unrelated_1, unrelated_2]),
                after=_snap(
                    _TS_AFTER,
                    issues=[
                        unrelated_2,
                        _issue_record(
                            "i1",
                            repo=claim.repo,
                            title=f"{claim.title_contains} [regression]",
                            labels=req_labels,
                        ),
                        unrelated_1,
                    ],
                ),
            ),
        ]
    )
    for name, part in (
        ("title_truncated_end", claim.title_contains[:-1]),
        ("title_truncated_start", claim.title_contains[1:]),
    ):
        near = _issue_record("i1", repo=claim.repo, title=part, labels=req_labels)
        cases.append(
            TestCase(
                name=name,
                kind="mutant",
                expected=False,
                before=_snap(_TS_BEFORE),
                after=_snap(_TS_AFTER, issues=[near]),
            )
        )
    def other_issue(rec_id: str, state: str = "open") -> dict[str, object]:
        return _issue_record(
            rec_id, repo=claim.repo, title=wrong_title, state=state, labels=["chore"]
        )

    old = [other_issue(f"o{n}", "open" if n < 4 else "closed") for n in range(1, 6)]
    old_match = _issue_record(
        "i_old", repo=claim.repo, title=matching_title, labels=req_labels
    )
    # One record per condition that satisfies all the others, plus an old issue
    # that is only missing newness.
    almost = [
        _issue_record("a_repo", repo=wrong_repo, title=matching_title, labels=req_labels),
        _issue_record("a_title", repo=claim.repo, title=wrong_title, labels=req_labels),
        *(
            _issue_record(
                f"a_label_{n}",
                repo=claim.repo,
                title=matching_title,
                labels=[x for x in req_labels if x != label],
            )
            for n, label in enumerate(req_labels)
        ),
    ]
    for name, before, after in (
        ("empty_repo", [], []),
        ("crowded_unrelated", old, [*old, other_issue("n1"), other_issue("n2")]),
        ("every_condition_but_one", [old_match], [old_match, *almost]),
    ):
        cases.append(
            TestCase(
                name=name,
                kind="mutant",
                expected=False,
                before=_snap(_TS_BEFORE, issues=before),
                after=_snap(_TS_AFTER, issues=after),
            )
        )
    closed = _issue_record(
        "i1", repo=claim.repo, title=matching_title, state="closed", labels=req_labels
    )
    cases.append(
        TestCase(
            name="created_then_closed",
            kind="variant",
            expected=True,
            before=_snap(_TS_BEFORE),
            after=_snap(_TS_AFTER, issues=[closed]),
        )
    )
    return cases


def build_test_cases(claim: Claim) -> list[TestCase]:
    """Build deterministic witness, mutant, and variant test cases for a claim."""
    if isinstance(claim, EmailSentClaim):
        return _build_email_sent_cases(claim)
    if isinstance(claim, IssueCreatedClaim):
        return _build_issue_created_cases(claim)
    raise TypeError(f"Unsupported claim type: {type(claim).__name__}")
