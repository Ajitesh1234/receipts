"""Receipts: verify AI agent claims against application state snapshots."""

from receipts.interpreter import CheckError, CheckResult, evaluate, evaluate_check
from receipts.snapshot import COLLECTION_FIELDS, EMAIL_FOLDERS, Snapshot

__all__ = [
    "COLLECTION_FIELDS",
    "CheckError",
    "CheckResult",
    "EMAIL_FOLDERS",
    "Snapshot",
    "evaluate",
    "evaluate_check",
]
