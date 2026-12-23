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
from receipts.gate import GateResult, gate
from receipts.interpreter import CheckError, CheckResult, evaluate, evaluate_check
from receipts.snapshot import COLLECTION_FIELDS, EMAIL_FOLDERS, Snapshot

__all__ = [
    "COLLECTION_FIELDS",
    "CheckError",
    "CheckResult",
    "Claim",
    "EMAIL_FOLDERS",
    "EmailSentClaim",
    "GateResult",
    "IssueCreatedClaim",
    "Snapshot",
    "TestCase",
    "build_test_cases",
    "email_sent",
    "evaluate",
    "evaluate_check",
    "gate",
    "issue_created",
]
