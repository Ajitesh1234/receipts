"""Read-only GitHubSnapshotSource backed by a Composio-compatible ToolClient."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from receipts.composio_client import ReadOnlyToolError, ToolClient
from receipts.snapshot import Snapshot

LIST_ISSUES_TOOL = "GITHUB_LIST_REPOSITORY_ISSUES"
VALID_ISSUE_STATES = frozenset({"open", "closed"})
DEFAULT_PER_PAGE = 100
DEFAULT_MAX_PAGES = 20
DEFAULT_TESTBED_REPO = "ajiteshbot/receipts-testbed"


class RepoNotAllowedError(ValueError):
    """Raised when a repository other than the configured repo is requested."""


class GitHubFetchError(RuntimeError):
    """Raised internally when GitHub issue fetching returns an error or bad shape."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _split_repo(repo: str) -> tuple[str, str]:
    if not isinstance(repo, str):
        raise ValueError("Repository must be a string in 'owner/repo' format")
    parts = repo.strip().split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Invalid repository format {repo!r}; expected 'owner/repo'")
    return parts[0], parts[1]


def _extract_issue_items(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, dict):
        raise GitHubFetchError(f"Unexpected tool response type: {type(raw).__name__}")

    if "successful" in raw and raw["successful"] is not True:
        err = raw.get("error") or "unknown error"
        raise GitHubFetchError(f"Tool execution failed: {err}")

    if raw.get("error") not in (None, ""):
        raise GitHubFetchError(f"Tool returned error: {raw['error']}")

    if "data" not in raw:
        raise GitHubFetchError("Tool response missing 'data' field")

    data = raw["data"]
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        if isinstance(data, dict) and data.get("incomplete_results") is True:
            raise GitHubFetchError("Tool response reported incomplete_results=true")
        matched_keys = [
            k for k in ("details", "issues", "items") if k in data
        ]
        if len(matched_keys) == 1 and isinstance(data[matched_keys[0]], list):
            items = data[matched_keys[0]]
        else:
            raise GitHubFetchError(
                f"Unexpected response data shape (keys={sorted(data.keys())})"
            )
    else:
        raise GitHubFetchError(f"Unexpected response data type: {type(data).__name__}")

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise GitHubFetchError(
                f"Expected issue dict at index {idx}, got {type(item).__name__}"
            )
    return items


def _normalize_issue(item: dict[str, Any], repo: str) -> dict[str, Any] | None:
    if item.get("pull_request") is not None:
        return None

    raw_id = item.get("id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, (int, str)) or str(raw_id) == "":
        raise GitHubFetchError(f"Issue missing valid stable 'id': {raw_id!r}")
    rec_id = str(raw_id)

    title = item.get("title")
    if not isinstance(title, str):
        raise GitHubFetchError(f"Issue {rec_id!r} missing string 'title'")

    state = item.get("state")
    if not isinstance(state, str) or state not in VALID_ISSUE_STATES:
        raise GitHubFetchError(f"Issue {rec_id!r} has invalid 'state': {state!r}")

    raw_labels = item.get("labels")
    if not isinstance(raw_labels, list):
        raise GitHubFetchError(f"Issue {rec_id!r} missing list 'labels'")
    labels: list[str] = []
    for lbl in raw_labels:
        if isinstance(lbl, str):
            labels.append(lbl)
        elif isinstance(lbl, dict) and isinstance(lbl.get("name"), str):
            labels.append(lbl["name"])
        else:
            raise GitHubFetchError(
                f"Issue {rec_id!r} contains malformed label entry"
            )

    return {
        "id": rec_id,
        "repo": repo,
        "title": title,
        "state": state,
        "labels": labels,
    }


class GitHubSnapshotSource:
    """SnapshotSource that reads open and closed issues for one GitHub repo."""

    def __init__(
        self,
        client: ToolClient,
        repo: str = DEFAULT_TESTBED_REPO,
        *,
        per_page: int = DEFAULT_PER_PAGE,
        max_pages: int = DEFAULT_MAX_PAGES,
        clock: Callable[[], str] = _utc_now_iso,
    ) -> None:
        owner, repo_name = _split_repo(repo)
        if not isinstance(per_page, int) or isinstance(per_page, bool) or not (1 <= per_page <= 100):
            raise ValueError("per_page must be an int between 1 and 100")
        if not isinstance(max_pages, int) or isinstance(max_pages, bool) or max_pages < 1:
            raise ValueError("max_pages must be a positive int")

        self.client = client
        self.repo = f"{owner}/{repo_name}"
        self.owner = owner
        self.repo_name = repo_name
        self.per_page = per_page
        self.max_pages = max_pages
        self._clock = clock
        self.last_error: str | None = None

    def _assert_allowed_repo(self, repo: str | None) -> None:
        if repo is not None and repo != self.repo:
            raise RepoNotAllowedError(
                f"Refusing repository {repo!r}; source is locked to {self.repo!r}"
            )

    def _fetch_all_issues(self) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        records: list[dict[str, Any]] = []

        for page in range(1, self.max_pages + 1):
            raw = self.client.execute_read(
                LIST_ISSUES_TOOL,
                {
                    "owner": self.owner,
                    "repo": self.repo_name,
                    "state": "all",
                    "sort": "created",
                    "direction": "asc",
                    "per_page": self.per_page,
                    "page": page,
                },
            )
            items = _extract_issue_items(raw)
            for item in items:
                normalized = _normalize_issue(item, self.repo)
                if normalized is None:
                    continue
                rec_id = normalized["id"]
                if rec_id in seen:
                    if seen[rec_id] != normalized:
                        raise GitHubFetchError(
                            f"Conflicting duplicate issue id {rec_id!r} across pages"
                        )
                    continue
                seen[rec_id] = normalized
                records.append(normalized)

            if len(items) < self.per_page:
                return records

        raise GitHubFetchError(
            f"Pagination limit reached ({self.max_pages} pages of {self.per_page})"
        )

    def take_snapshot(self, repo: str | None = None) -> Snapshot:
        """Collect a Snapshot containing 'issues', or omit 'issues' on failure."""
        self._assert_allowed_repo(repo)
        self.last_error = None
        try:
            issues = self._fetch_all_issues()
        except (ReadOnlyToolError, RepoNotAllowedError):
            raise
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            self.last_error = reason
            return Snapshot(
                source=f"github:{self.repo}",
                taken_at=self._clock(),
                collections={},
                errors={"issues": reason},
            )

        return Snapshot(
            source=f"github:{self.repo}",
            taken_at=self._clock(),
            collections={"issues": issues},
        )
