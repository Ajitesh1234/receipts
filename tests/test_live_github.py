from types import SimpleNamespace

from receipts.composio_client import ComposioToolClient, FakeToolClient
from receipts.live_github import run_live_github


def _issue(i, title):
    return {"id": i, "title": title, "state": "open", "labels": []}


def _run(pages):
    client = FakeToolClient(lambda slug, args: {"successful": True, "data": pages.pop(0)})
    lines = []
    code = run_live_github("login bug", client=client, wait=lambda _: None, out=lines.append)
    return code, "\n".join(lines)


def test_new_issue_is_verified():
    code, text = _run([[], [_issue(1, "Login bug on mobile")]])
    assert code == 0 and '"verdict": "verified"' in text


def test_no_new_issue_is_contradicted():
    old = [_issue(1, "Login bug on mobile")]
    code, text = _run([old, old])
    assert code == 0 and '"verdict": "contradicted"' in text


def test_read_failure_stops_before_asking_the_user():
    client = FakeToolClient(lambda slug, args: {"successful": False, "error": "boom"})
    lines = []
    assert run_live_github("x", client=client, wait=lambda _: 1 / 0, out=lines.append) == 2
    assert "boom" in lines[0]


def test_latest_is_resolved_to_a_concrete_version():
    sent = []

    class Tools:
        def get_raw_composio_tool_by_slug(self, slug):
            return SimpleNamespace(version="20260101_00")

        def execute(self, **kwargs):
            sent.append(kwargs["version"])
            return {"successful": True, "data": []}

    client = ComposioToolClient("key", "user", sdk_client=SimpleNamespace(tools=Tools()))
    client.execute_read("GITHUB_LIST_REPOSITORY_ISSUES", {})
    assert sent == ["20260101_00"]


def test_each_tool_gets_its_own_version():
    class Tools:
        def get_raw_composio_tool_by_slug(self, slug):
            return SimpleNamespace(version=f"version-of-{slug}")

    client = ComposioToolClient("key", "user", sdk_client=SimpleNamespace(tools=Tools()))
    assert client._resolve_version("A") == "version-of-A"
    assert client._resolve_version("B") == "version-of-B"
