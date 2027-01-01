"""Post a receipt as a GitHub issue, only after a person approves it.

This is the one place Receipts writes to an app. It is kept apart from the
checking code, which has no write tool, and it can only write to the test
repository. Afterwards it does not take "success" as proof: it reads the
issues again and prints a receipt for its own post.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Callable

from receipts.claims import issue_created
from receipts.composio_client import (
    ComposioToolClient, ToolClient, _read_env_keys, redact_secret,
)
from receipts.github_source import DEFAULT_TESTBED_REPO, GitHubSnapshotSource
from receipts.live_github import issue_check
from receipts.settle import read_until
from receipts.verify import build_receipt

WRITE_TOOL = "GITHUB_CREATE_AN_ISSUE"
_VERDICTS = ("verified", "contradicted", "cannot_tell")
_MAX_CHARS = 50_000
_READ_BACK_DELAYS = (3, 7, 20)
_SECRETS = frozenset({"NEBIUS_API_KEY", "TAVILY_API_KEY", "COMPOSIO_API_KEY"})


def _summary(text: str) -> str:
    """The verdict of one claim, or a count of each verdict for several."""
    try:
        data = json.loads(text)
        claims = data.get("claims")
        found = [c.get("verdict") for c in claims] if isinstance(claims, list) else []
        if found and all(v in _VERDICTS for v in found):
            return ", ".join(
                f"{found.count(v)} {v}" for v in _VERDICTS if v in found)
        verdict = data.get("verdict")
    except (ValueError, AttributeError):
        return "report"
    return verdict if verdict in _VERDICTS else "report"


def build_issue(text: str, now: datetime) -> tuple[str, str]:
    """A fixed title, and the receipt inside a code block.

    Receipts quote agents and web pages. In a code block their text cannot
    mention people, link anywhere or pose as part of the message.
    """
    kind = _summary(text)
    title = f"Receipt: {kind} ({now.strftime('%Y-%m-%d %H:%M:%S')} UTC)"
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    body = f"Posted after a person approved it.\n\n{fence}\n{text.strip()}\n{fence}\n"
    return title, body


class IssueWriter:
    """Creates issues in the test repository and can do nothing else."""

    def __init__(self, client: ComposioToolClient) -> None:
        self._client = client

    def create_issue(self, title: str, body: str) -> None:
        owner, repo = DEFAULT_TESTBED_REPO.split("/")
        client = self._client
        try:
            result = client._sdk.tools.execute(
                slug=WRITE_TOOL,
                arguments={"owner": owner, "repo": repo, "title": title, "body": body},
                user_id=client._user_id,
                version=client._resolve_version(WRITE_TOOL),
            )
        except Exception as exc:
            raise RuntimeError(
                f"Composio tool call failed: {redact_secret(str(exc), client._api_key)}"
            ) from None
        if hasattr(result, "model_dump"):
            result = result.model_dump()
        if not isinstance(result, dict) or result.get("successful") is not True:
            error = result.get("error") if isinstance(result, dict) else result
            raise RuntimeError(redact_secret(f"Not created: {error}", client._api_key))


def holds_a_key(text: str, env_path: Path) -> bool:
    values = [*_read_env_keys(env_path, _SECRETS).values(),
              *(os.environ.get(name, "") for name in _SECRETS)]
    return any(value.strip() and value.strip() in text for value in values)


def run_publish(
    path: Path,
    *,
    ask: Callable[[str], str] = input,
    out: Callable[[str], object] = print,
    reader: ToolClient | None = None,
    writer: Any | None = None,
    now: datetime | None = None,
    env_path: Path = Path(".env"),
) -> int:
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        out(f"Could not read {path}: {exc}")
        return 2
    if not text.strip() or len(text) > _MAX_CHARS:
        out(f"The file must hold between 1 and {_MAX_CHARS} characters")
        return 2
    if holds_a_key(text, env_path):
        out("Refused: the file contains one of your API keys.")
        return 2
    title, body = build_issue(text, now or datetime.now(timezone.utc))
    out(f"Repository: {DEFAULT_TESTBED_REPO}\nTitle: {title}\n\n{body}")
    if ask("Type post to create this issue, anything else to stop: ").strip() != "post":
        out("Nothing was sent.")
        return 1
    try:
        if reader is None or writer is None:
            client = ComposioToolClient.from_env()
            reader, writer = client, IssueWriter(client)
    except Exception as exc:
        out(f"Could not start: {exc}")
        return 2

    source = GitHubSnapshotSource(reader, DEFAULT_TESTBED_REPO)
    before = source.take_snapshot()
    try:
        writer.create_issue(title, body)
    except RuntimeError as exc:
        out(str(exc))
        return 2
    claim = issue_created(DEFAULT_TESTBED_REPO, title)
    check = issue_check(claim)

    def found(after: Any) -> bool:
        return build_receipt(claim, check, before, after)["verdict"] == "verified"

    out("Composio reported success. Reading the issues back:")
    after = read_until(source.take_snapshot, found, _READ_BACK_DELAYS, out)
    receipt = build_receipt(claim, check, before, after)
    if receipt["verdict"] == "contradicted":
        # The write has only just happened, so absence is not proof.
        receipt["verdict"] = "cannot_tell"
        receipt["observation"] = (
            f"Composio reported success, but the issue had not shown after "
            f"{sum(_READ_BACK_DELAYS)} seconds. Reading can lag behind writing. "
            "Look in the repository before posting again.")
    out(json.dumps(receipt, indent=2))
    return 0 if receipt["verdict"] == "verified" else 1
