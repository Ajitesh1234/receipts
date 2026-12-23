"""Offline tests for GitHubSnapshotSource and read-only Composio client."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from receipts import (
    ComposioToolClient,
    ConfigError,
    FakeToolClient,
    GitHubSnapshotSource,
    ReadOnlyToolError,
    RepoNotAllowedError,
    issue_created,
    load_composio_config,
    verify,
)


def _gh_issue(
    issue_id: int,
    title: str,
    *,
    state: str = "open",
    labels: list | None = None,
    is_pr: bool = False,
) -> dict:
    rec = {
        "id": issue_id,
        "number": issue_id % 1000,
        "title": title,
        "state": state,
        "labels": labels if labels is not None else [{"name": "bug"}],
    }
    if is_pr:
        rec["pull_request"] = {"url": f"https://api.github.com/pulls/{issue_id}"}
    return rec


def _issue_check(repo: str, title_contains: str, labels: list[str]) -> dict:
    return {
        "op": "exists",
        "collection": "issues",
        "scope": "new",
        "where": [
            {"field": "repo", "is": "eq", "value": repo},
            {"field": "title", "is": "contains_ci", "value": title_contains},
            *[{"field": "labels", "is": "contains", "value": lbl} for lbl in labels],
        ],
    }


def test_pagination_closed_issues_and_pr_exclusion():
    pages = {
        1: [
            _gh_issue(101, "First open issue", state="open", labels=[{"name": "bug"}]),
            _gh_issue(102, "A pull request", state="open", is_pr=True),
        ],
        2: [
            _gh_issue(103, "Closed issue", state="closed", labels=[{"name": "done"}, "triage"]),
        ],
    }

    def handler(slug, args):
        assert slug == "GITHUB_LIST_REPOSITORY_ISSUES"
        assert args["owner"] == "ajiteshbot"
        assert args["repo"] == "receipts-testbed"
        assert args["state"] == "all"
        assert args["sort"] == "created"
        assert args["direction"] == "asc"
        return {"successful": True, "data": pages[args["page"]]}

    client = FakeToolClient(handler)
    src = GitHubSnapshotSource(client, per_page=2, clock=lambda: "2026-12-23T00:00:00Z")
    snap = src.take_snapshot()

    assert src.last_error is None
    assert len(client.calls) == 2
    issues = snap.records("issues")
    assert issues == [
        {
            "id": "101",
            "repo": "ajiteshbot/receipts-testbed",
            "title": "First open issue",
            "state": "open",
            "labels": ["bug"],
        },
        {
            "id": "103",
            "repo": "ajiteshbot/receipts-testbed",
            "title": "Closed issue",
            "state": "closed",
            "labels": ["done", "triage"],
        },
    ]


def test_stable_id_preserved_when_title_changes():
    current_title = "Original title"

    def handler(_slug, _args):
        return {"successful": True, "data": {"details": [_gh_issue(999999, current_title)]}}

    src = GitHubSnapshotSource(FakeToolClient(handler), clock=lambda: "2026-12-23T00:00:00Z")
    snap_1 = src.take_snapshot()
    current_title = "Renamed title"
    snap_2 = src.take_snapshot()

    assert snap_1.records("issues")[0]["id"] == "999999"
    assert snap_2.records("issues")[0]["id"] == "999999"
    assert snap_2.records("issues")[0]["title"] == "Renamed title"


def test_empty_repo_returns_empty_list():
    client = FakeToolClient(lambda _s, _a: {"successful": True, "data": []})
    src = GitHubSnapshotSource(client, clock=lambda: "2026-12-23T00:00:00Z")
    snap = src.take_snapshot()

    assert src.last_error is None
    assert snap.has_collection("issues") is True
    assert snap.records("issues") == []


def test_error_and_partial_page_omit_issues_and_give_cannot_tell():
    def failing_page_2(_slug, args):
        if args["page"] == 1:
            return {"successful": True, "data": [_gh_issue(1, "One"), _gh_issue(2, "Two")]}
        raise RuntimeError("rate limit exceeded")

    src = GitHubSnapshotSource(
        FakeToolClient(failing_page_2),
        per_page=2,
        clock=lambda: "2026-12-23T00:00:00Z",
    )
    before = GitHubSnapshotSource(
        FakeToolClient(lambda _s, _a: {"successful": True, "data": []}),
        clock=lambda: "2026-12-23T00:00:00Z",
    ).take_snapshot()
    after = src.take_snapshot()

    assert after.has_collection("issues") is False
    assert "rate limit exceeded" in after.errors["issues"]
    assert src.last_error == after.errors["issues"]

    claim = issue_created("ajiteshbot/receipts-testbed", "One", ["bug"])
    check = _issue_check("ajiteshbot/receipts-testbed", "One", ["bug"])
    receipt = json.loads(verify(claim, check, before, after, []))
    assert receipt["verdict"] == "cannot_tell"
    assert "rate limit exceeded" in receipt["observation"]


def test_pagination_limit_hit_omits_issues():
    client = FakeToolClient(
        lambda _s, args: {"successful": True, "data": [_gh_issue(args["page"] * 10 + i, "X") for i in range(2)]}
    )
    src = GitHubSnapshotSource(
        client,
        per_page=2,
        max_pages=2,
        clock=lambda: "2026-12-23T00:00:00Z",
    )
    snap = src.take_snapshot()

    assert snap.has_collection("issues") is False
    assert "Pagination limit reached" in snap.errors["issues"]


@pytest.mark.parametrize(
    "bad_response",
    [
        "not a dict",
        {"successful": False, "error": "boom", "data": []},
        {"successful": True, "error": "upstream error", "data": []},
        {"successful": True},
        {"successful": True, "data": {}},
        {"successful": True, "data": {"incomplete_results": True, "details": []}},
        {"successful": True, "data": ["not a dict"]},
        {"successful": True, "data": [{"id": 1, "title": "x", "state": "archived", "labels": []}]},
        {"successful": True, "data": [{"id": 1, "title": 123, "state": "open", "labels": []}]},
        {"successful": True, "data": [{"id": 1, "title": "x", "state": "open", "labels": [{"no_name": 1}]}]},
    ],
)
def test_malformed_responses_omit_issues_and_give_cannot_tell(bad_response):
    src = GitHubSnapshotSource(
        FakeToolClient(lambda _s, _a: bad_response),
        clock=lambda: "2026-12-23T00:00:00Z",
    )
    before = GitHubSnapshotSource(
        FakeToolClient(lambda _s, _a: {"successful": True, "data": []}),
        clock=lambda: "2026-12-23T00:00:00Z",
    ).take_snapshot()
    after = src.take_snapshot()

    assert after.has_collection("issues") is False
    assert "issues" in after.errors

    claim = issue_created("ajiteshbot/receipts-testbed", "x", [])
    receipt = json.loads(verify(claim, _issue_check("ajiteshbot/receipts-testbed", "x", []), before, after, []))
    assert receipt["verdict"] == "cannot_tell"


def test_write_tool_is_refused_before_any_call():
    called = False

    def handler(_slug, _args):
        nonlocal called
        called = True
        return {}

    fake = FakeToolClient(handler)
    with pytest.raises(ReadOnlyToolError):
        fake.execute_read("GITHUB_CREATE_AN_ISSUE", {"owner": "ajiteshbot", "repo": "receipts-testbed"})
    assert called is False
    assert fake.calls == []

    sdk_called = False

    def sdk_exec(**_kwargs):
        nonlocal sdk_called
        sdk_called = True
        return {}

    sdk_stub = SimpleNamespace(tools=SimpleNamespace(execute=sdk_exec))
    real_wrapper = ComposioToolClient("secret-key", "user-1", sdk_client=sdk_stub)
    with pytest.raises(ReadOnlyToolError):
        real_wrapper.execute_read("GITHUB_UPDATE_AN_ISSUE", {})
    assert sdk_called is False


def test_other_repo_is_refused_before_any_call():
    fake = FakeToolClient(lambda _s, _a: {"successful": True, "data": []})
    src = GitHubSnapshotSource(fake, repo="ajiteshbot/receipts-testbed")

    with pytest.raises(RepoNotAllowedError):
        src.take_snapshot(repo="ajiteshbot/other-repo")
    assert fake.calls == []


def test_env_fallback_and_secret_redaction(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nCOMPOSIO_API_KEY='super-secret-value'\nCOMPOSIO_USER_ID=u-123\n",
        encoding="utf-8",
    )
    api_key, user_id = load_composio_config(env={}, env_path=env_file)
    assert api_key == "super-secret-value"
    assert user_id == "u-123"

    # Environment takes precedence over .env
    api_key_2, user_id_2 = load_composio_config(
        env={"COMPOSIO_API_KEY": "env-key"}, env_path=env_file
    )
    assert api_key_2 == "env-key"
    assert user_id_2 == "u-123"

    with pytest.raises(ConfigError):
        load_composio_config(env={}, env_path=tmp_path / "missing.env")

    def leaking_exec(**_kwargs):
        raise RuntimeError("auth failed for super-secret-value")

    sdk_stub = SimpleNamespace(
        tools=SimpleNamespace(
            execute=leaking_exec,
            get_raw_composio_tool_by_slug=lambda _slug: SimpleNamespace(version="1"),
        )
    )
    client = ComposioToolClient("super-secret-value", "u-123", sdk_client=sdk_stub)
    with pytest.raises(RuntimeError) as exc_info:
        client.execute_read("GITHUB_LIST_REPOSITORY_ISSUES", {"owner": "a", "repo": "b"})
    assert "super-secret-value" not in str(exc_info.value)
    assert "[REDACTED]" in str(exc_info.value)
