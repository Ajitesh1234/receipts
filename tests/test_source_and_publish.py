from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from receipts.composio_client import FakeToolClient, ReadOnlyToolError, enforce_read_only_tool
from receipts import settle
from receipts.publish import WRITE_TOOL, IssueWriter, build_issue, run_publish
from receipts.source_check import (
    EXTRACT_URL, SourceError, check_source, extract, run_source,
)

PAGE = ("Rate limits. " + "Filler words about the service. " * 10
        + "The **free plan** allows [up to 1,000](http://x) requests per month. "
        "Paid plans allow 1500 requests per minute. Retries are not supported.")


@pytest.mark.parametrize("quote", [
    "The free plan allows up to 1000 requests per month.",
    "the free plan allows up to 1,000 requests",
    "\u201cPaid plans allow 1500 requests per minute\u201d",
])
def test_words_on_the_page_are_verified(quote):
    assert check_source("https://x.test", quote, PAGE)["verdict"] == "verified"


@pytest.mark.parametrize("quote", [
    "The free plan allows up to 5000 requests per month",
    "Paid plans allow 500 requests per minute",     # not inside 1500
    "Paid plans allow 150 requests per minute",
    "Retries are supported on every plan",
])
def test_changed_words_are_contradicted(quote):
    assert check_source("https://x.test", quote, PAGE)["verdict"] == "contradicted"


def test_a_changed_number_shows_the_real_passage():
    receipt = check_source(
        "https://x.test", "The free plan allows up to 5000 requests per month", PAGE)
    assert "1000 requests" in receipt["closest_text"]


@pytest.mark.parametrize("quote, page", [
    ("500 requests", PAGE),                              # too short to mean anything
    ("The free plan ... requests per month", PAGE),      # a gap could hide anything
    ("The free plan allows up to 1000", None),
    ("The free plan allows up to 1000", "Enable JavaScript to view."),
])
def test_missing_information_is_never_guessed(quote, page):
    assert check_source("https://x.test", quote, page)["verdict"] == "cannot_tell"


def test_extract_calls_tavily_and_hides_the_key():
    seen = {}

    def post(url, headers, body, timeout):
        seen.update(url=url, auth=headers["Authorization"], body=json.loads(body))
        return json.dumps({"results": [{"url": "u", "raw_content": "text"}]}).encode()

    assert extract("https://x.test", "tvly-secret", post) == "text"
    assert seen["url"] == EXTRACT_URL and seen["body"]["urls"] == ["https://x.test"]
    failed = json.dumps({"results": [], "failed_results": [{"error": "bad tvly-secret"}]})
    with pytest.raises(SourceError) as caught:
        extract("https://x.test", "tvly-secret", lambda *a: failed.encode())
    assert "tvly-secret" not in str(caught.value)


def test_source_command(tmp_path):
    lines, env = [], {"TAVILY_API_KEY": "k"}
    saved = tmp_path / "r.json"
    assert run_source("https://x.test", "Retries are not supported.", saved, lines.append,
                      lambda url, key: PAGE, env) == 0
    assert json.loads(saved.read_text())["verdict"] == "verified"

    def down(url, key):
        raise SourceError("Tavily could not extract the page: timeout")

    lines.clear()
    assert run_source("https://x.test", "Retries are not supported.", None, lines.append,
                      down, env) == 0
    assert json.loads(lines[0])["verdict"] == "cannot_tell"
    assert run_source("file:///etc/passwd", "a b c d", None, lines.append, down, env) == 2


class FakeRepo:
    """Issues in memory, read and written through separate doors."""

    def __init__(self, keeps=True):
        self.issues, self.keeps = [], keeps
        self.reader = FakeToolClient(lambda tool, args: {
            "successful": True, "data": {"issues": list(self.issues) if args["page"] == 1 else []}})

    def create_issue(self, title, body):
        if self.keeps:
            number = len(self.issues) + 1
            self.issues.append({"id": number, "number": number, "title": title,
                                "state": "open", "labels": []})


def _publish(tmp_path, repo, answer, text='{"verdict": "contradicted"}'):
    path = tmp_path / "receipt.json"
    path.write_text(text)
    lines = []
    code = run_publish(path, ask=lambda prompt: answer, out=lines.append,
                       reader=repo.reader, writer=repo,
                       now=datetime(2026, 12, 25, tzinfo=timezone.utc))
    return code, "\n".join(lines)


@pytest.mark.parametrize("answer", ["", "yes", "y", "POST", "no"])
def test_nothing_is_sent_without_the_exact_word(tmp_path, answer):
    repo = FakeRepo()
    code, text = _publish(tmp_path, repo, answer)
    assert code == 1 and repo.issues == [] and "Nothing was sent." in text
    assert repo.reader.calls == []


def test_a_file_holding_a_key_is_refused(tmp_path):
    env, path, lines = tmp_path / ".env", tmp_path / "r.txt", []
    env.write_text("COMPOSIO_API_KEY=ak-very-secret\n")
    path.write_text("error: bad key ak-very-secret")
    repo = FakeRepo()
    assert run_publish(path, ask=lambda p: "post", out=lines.append, reader=repo.reader,
                       writer=repo, env_path=env) == 2
    assert repo.issues == [] and "ak-very-secret" not in "\n".join(lines)


def test_an_approved_post_is_read_back(tmp_path):
    repo = FakeRepo()
    code, text = _publish(tmp_path, repo, "post")
    assert code == 0 and '"verdict": "verified"' in text
    assert repo.issues[0]["title"] == "Receipt: contradicted (2026-12-25 00:00:00 UTC)"


def test_success_without_a_saved_issue_is_never_called_verified(tmp_path, pauses):
    code, text = _publish(tmp_path, FakeRepo(keeps=False), "post")
    assert code == 1 and '"verdict": "cannot_tell"' in text
    assert '"verdict": "contradicted", "observation"' not in text
    assert pauses == [3, 7, 20]


def test_a_slow_list_is_read_again_before_any_verdict(tmp_path, pauses, monkeypatch):
    repo = FakeRepo()
    create, late = repo.create_issue, []
    repo.create_issue = lambda title, body: late.append((title, body))

    def appear(seconds):
        pauses.append(seconds)
        if late:
            create(*late.pop())

    monkeypatch.setattr(settle, "pause", appear)
    code, text = _publish(tmp_path, repo, "post")
    assert code == 0 and '"verdict": "verified"' in text and pauses == [3]


def test_quoted_text_cannot_leave_the_code_block():
    nasty = '{"verdict": "@everyone"}\n````\n@octocat [click](http://bad)'
    title, body = build_issue(nasty, datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert "@" not in title
    assert body.startswith("Posted after a person approved it.\n\n`````\n")
    assert body.endswith("\n`````\n")


def test_the_writer_uses_one_tool_and_one_repository():
    calls = []

    class Sdk:
        class tools:
            @staticmethod
            def execute(**kwargs):
                calls.append(kwargs)
                return {"successful": True}

    class Client:
        _sdk, _user_id, _api_key = Sdk(), "u", "k"
        _resolve_version = staticmethod(lambda slug: "1")

    IssueWriter(Client()).create_issue("t", "b")
    assert calls[0]["slug"] == WRITE_TOOL
    assert (calls[0]["arguments"]["owner"], calls[0]["arguments"]["repo"]) == (
        "ajiteshbot", "receipts-testbed")


def test_the_checking_code_has_no_write_tool():
    with pytest.raises(ReadOnlyToolError):
        enforce_read_only_tool(WRITE_TOOL)
    package = Path(__file__).parent.parent / "receipts"
    users = {p.name for p in package.glob("*.py")
             if "receipts.publish" in p.read_text(encoding="utf-8")}
    assert users == {"__main__.py"}


def test_a_receipt_with_several_claims_is_titled_by_its_verdicts():
    text = json.dumps({"claims": [{"verdict": "verified"}, {"verdict": "contradicted"},
                                  {"verdict": "verified"}]})
    title, _ = build_issue(text, datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert title == "Receipt: 2 verified, 1 contradicted (2027-01-01 00:00:00 UTC)"
    assert build_issue('{"claims": [{"verdict": "@everyone"}]}',
                       datetime(2027, 1, 1, tzinfo=timezone.utc))[0].startswith(
        "Receipt: report ")
