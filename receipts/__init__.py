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
from receipts.composio_client import (
    ALLOWED_GITHUB_READ_TOOLS,
    ComposioToolClient,
    ConfigError,
    FakeToolClient,
    ReadOnlyToolError,
    ToolClient,
    load_composio_config,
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
from receipts.github_source import (
    DEFAULT_TESTBED_REPO,
    GitHubSnapshotSource,
    RepoNotAllowedError,
)
from receipts.interpreter import CheckError, CheckResult, evaluate, evaluate_check
from receipts.snapshot import COLLECTION_FIELDS, EMAIL_FOLDERS, Snapshot
from receipts.sources import InMemorySnapshotSource, SnapshotSource
from receipts.verify import build_receipt, verify

__all__ = [
    "ALLOWED_GITHUB_READ_TOOLS",
    "AnnotatedChange",
    "COLLECTION_FIELDS",
    "CheckError",
    "CheckResult",
    "Claim",
    "ComposioToolClient",
    "ConfigError",
    "DEFAULT_TESTBED_REPO",
    "EMAIL_FOLDERS",
    "EmailSentClaim",
    "FakeToolClient",
    "GateResult",
    "GitHubSnapshotSource",
    "InMemorySnapshotSource",
    "IssueCreatedClaim",
    "ReadOnlyToolError",
    "RepoNotAllowedError",
    "Snapshot",
    "SnapshotDiff",
    "SnapshotSource",
    "StateChange",
    "TestCase",
    "ToolClient",
    "annotate_changes",
    "build_receipt",
    "build_test_cases",
    "diff",
    "email_sent",
    "evaluate",
    "evaluate_check",
    "find_unclaimed_changes",
    "gate",
    "issue_created",
    "load_composio_config",
    "verify",
]
