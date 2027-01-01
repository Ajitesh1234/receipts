"""Live check of several claims across Gmail, GitHub and cited pages in one run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from receipts.claims import email_sent, issue_created
from receipts.composio_client import ComposioToolClient, ConfigError, ToolClient
from receipts.github_source import DEFAULT_TESTBED_REPO, GitHubSnapshotSource
from receipts.gmail_source import GmailSnapshotSource
from receipts.live_github import issue_check
from receipts.live_gmail import email_check
from receipts.multi import build_run_receipt
from receipts.settle import read_until
from receipts.snapshot import Snapshot
from receipts.source_check import extract, load_tavily_key, receipt_for, valid_url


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
    sources: Sequence[Sequence[str]] = (),
    *,
    save: Path | None = None,
    client: ToolClient | None = None,
    wait: Callable[[str], object] = input,
    out: Callable[[str], object] = print,
    fetch: Callable[[str, str], str] = extract,
    env: Mapping[str, str] | None = None,
) -> int:
    """Check every claim and print one receipt.

    Emails and issues need a snapshot before and after the user acts. A cited
    page needs neither: Tavily fetches it and code looks for the words.
    """
    values = [v for pair in [*emails, *sources] for v in pair] + list(issues)
    if not values or not all(v.strip() for v in values):
        out("Give at least one --email TO SUBJECT, --issue TITLE or --source URL QUOTE, "
            "none empty")
        return 2
    if not all(valid_url(url.strip()) for url, _ in sources):
        out("--source needs a plain http or https address")
        return 2
    key = ""
    if sources:
        # Before anyone is asked to act, so a missing key costs them nothing.
        try:
            key = load_tavily_key(env)
        except ConfigError as exc:
            out(f"Could not start: {exc}")
            return 2

    receipt: dict[str, Any] = {"claims": []}
    if emails or issues:
        app_receipt = _check_apps(emails, issues, client, wait, out)
        if app_receipt is None:
            return 2
        receipt = app_receipt
    for url, quote in sources:
        receipt["claims"].append(receipt_for(url.strip(), quote, key, fetch))

    text = json.dumps(receipt, indent=2)
    out(text)
    if save is not None:
        save.parent.mkdir(parents=True, exist_ok=True)
        save.write_text(text + "\n", encoding="utf-8")
        out(f"Saved to {save}")
    return 0


def _check_apps(
    emails: Sequence[Sequence[str]],
    issues: Sequence[str],
    client: ToolClient | None,
    wait: Callable[[str], object],
    out: Callable[[str], object],
) -> dict[str, Any] | None:
    """Snapshot both apps, wait while the user acts, snapshot again."""
    try:
        client = client or ComposioToolClient.from_env()
    except Exception as exc:
        out(f"Could not start: {exc}")
        return None

    gmail = GmailSnapshotSource(client)
    github = GitHubSnapshotSource(client, DEFAULT_TESTBED_REPO)
    before = _combine(gmail.take_snapshot(), github.take_snapshot())
    for name, reason in before.errors.items():
        out(f"Could not read {name}: {reason}")
    if not before.collections:
        return None

    wait("Do the actions in your browser, wait 10 seconds, then press Enter... ")

    items = []
    for to, subject in emails:
        claim = email_sent(to.strip(), subject.strip())
        items.append((claim, email_check(claim)))
    for title in issues:
        issue = issue_created(github.repo, title.strip())
        items.append((issue, issue_check(issue)))


    def found(after: Snapshot) -> bool:
        claims = build_run_receipt(items, before, after)["claims"]
        return all(c["verdict"] == "verified" for c in claims)

    after = read_until(
        lambda: _combine(gmail.take_snapshot(), github.take_snapshot()),
        found, (20,), out)
    return build_run_receipt(items, before, after)
