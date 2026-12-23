"""Live check of several claims across Gmail and GitHub in one run."""

from __future__ import annotations

import json
from typing import Callable, Sequence

from receipts.claims import email_sent, issue_created
from receipts.composio_client import ComposioToolClient, ToolClient
from receipts.github_source import DEFAULT_TESTBED_REPO, GitHubSnapshotSource
from receipts.gmail_source import GmailSnapshotSource
from receipts.live_github import issue_check
from receipts.live_gmail import email_check
from receipts.multi import build_run_receipt
from receipts.snapshot import Snapshot


def _combine(*parts: Snapshot) -> Snapshot:
    collections: dict = {}
    errors: dict = {}
    for part in parts:
        collections.update(part.collections)
        errors.update(part.errors)
    return Snapshot(
        source="+".join(p.source for p in parts),
        taken_at=parts[0].taken_at,
        collections=collections,
        errors=errors,
    )


def run_live(
    emails: Sequence[Sequence[str]] = (),
    issues: Sequence[str] = (),
    *,
    client: ToolClient | None = None,
    wait: Callable[[str], object] = input,
    out: Callable[[str], object] = print,
) -> int:
    """Snapshot both apps, wait while the user acts, snapshot again, report."""
    values = [v for pair in emails for v in pair] + list(issues)
    if not values or not all(v.strip() for v in values):
        out("Give at least one --email TO SUBJECT or --issue TITLE, none empty")
        return 2
    try:
        client = client or ComposioToolClient.from_env()
    except Exception as exc:
        out(f"Could not start: {exc}")
        return 2

    gmail = GmailSnapshotSource(client)
    github = GitHubSnapshotSource(client, DEFAULT_TESTBED_REPO)
    before = _combine(gmail.take_snapshot(), github.take_snapshot())
    for name, reason in before.errors.items():
        out(f"Could not read {name}: {reason}")
    if not before.collections:
        return 2

    wait("Do the actions in your browser, wait 10 seconds, then press Enter... ")
    after = _combine(gmail.take_snapshot(), github.take_snapshot())

    items = []
    for to, subject in emails:
        claim = email_sent(to.strip(), subject.strip())
        items.append((claim, email_check(claim)))
    for title in issues:
        issue = issue_created(github.repo, title.strip())
        items.append((issue, issue_check(issue)))

    out(json.dumps(build_run_receipt(items, before, after), indent=2))
    return 0
