"""Receipts: verify AI agent claims against application state snapshots."""

from receipts.claims import (
    Claim,
    EmailSentClaim,
    IssueCreatedClaim,
    TestCase,
    build_test_cases,
    email_sent,
    issue_created,
)
from receipts.diff import (
    AnnotatedChange,
    SnapshotDiff,
    StateChange,
    annotate_changes,
    diff,
    find_unclaimed_changes,
)
from receipts.gate import GateResult, gate
from receipts.interpreter import CheckError, CheckResult, evaluate, evaluate_check
from receipts.snapshot import COLLECTION_FIELDS, EMAIL_FOLDERS, Snapshot

__all__ = [
    "AnnotatedChange",
    "COLLECTION_FIELDS",
    "CheckError",
    "CheckResult",
    "Claim",
    "EMAIL_FOLDERS",
    "EmailSentClaim",
    "GateResult",
    "IssueCreatedClaim",
    "Snapshot",
    "SnapshotDiff",
    "StateChange",
    "TestCase",
    "annotate_changes",
    "build_test_cases",
    "diff",
    "email_sent",
    "evaluate",
    "evaluate_check",
    "find_unclaimed_changes",
    "gate",
    "issue_created",
]
