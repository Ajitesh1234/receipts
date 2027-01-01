"""Live check: did a new issue really appear in the test repo?"""

from __future__ import annotations

import json
from typing import Callable, Sequence

from receipts.claims import IssueCreatedClaim, issue_created
from receipts.composio_client import ComposioToolClient, ToolClient
from receipts.github_source import DEFAULT_TESTBED_REPO, GitHubSnapshotSource
from receipts.settle import read_until
from receipts.verify import build_receipt


def issue_check(claim: IssueCreatedClaim) -> dict[str, object]:
    """Ready-made check for issue_created. It still has to pass the gate."""
    where = [
        {"field": "repo", "is": "eq", "value": claim.repo},
        {"field": "title", "is": "contains_ci", "value": claim.title_contains},
    ]
    where += [{"field": "labels", "is": "contains", "value": x} for x in claim.labels]
    return {"op": "exists", "collection": "issues", "scope": "new", "where": where}


def run_live_github(
    title: str,
    labels: Sequence[str] = (),
    *,
    client: ToolClient | None = None,
    wait: Callable[[str], object] = input,
    out: Callable[[str], object] = print,
) -> int:
    """Snapshot, wait for the user to act in the browser, snapshot again, report."""
    if not title.strip():
        out("--title must not be empty")
        return 2
    try:
        client = client or ComposioToolClient.from_env()
    except Exception as exc:
        out(f"Could not start: {exc}")
        return 2

    source = GitHubSnapshotSource(client, DEFAULT_TESTBED_REPO)
    before = source.take_snapshot()
    if not before.has_collection("issues"):
        out(f"Could not read issues: {source.last_error}")
        return 2

    out(f"Read {len(before.records('issues'))} issue(s) from {source.repo}.")
    wait("Now create the issue in your browser, then press Enter here... ")

    claim = issue_created(source.repo, title, labels)
    after = read_until(
        source.take_snapshot,
        lambda now: build_receipt(claim, issue_check(claim), before, now)["verdict"]
        == "verified",
        (20,), out)
    receipt = build_receipt(claim, issue_check(claim), before, after)
    out(json.dumps(receipt, indent=2))
    return 0
