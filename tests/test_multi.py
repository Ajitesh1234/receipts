import json

from receipts.claims import email_sent
from receipts.composio_client import FakeToolClient
from receipts.diff import diff, find_unclaimed_changes
from receipts.live import run_live
from receipts.live_gmail import email_check
from receipts.multi import build_run_receipt
from receipts.snapshot import Snapshot


def mail(rec_id, subject="Q4 report", folder="sent", to="a@x.com"):
    return {"id": rec_id, "folder": folder, "to": [to], "cc": [], "subject": subject, "labels": []}


def snap(*emails):
    return Snapshot(source="s", taken_at="t", collections={"emails": list(emails)})


def run(subjects, after):
    claims = [email_sent("a@x.com", s) for s in subjects]
    return build_run_receipt([(c, email_check(c)) for c in claims], snap(), after)


def verdicts(receipt):
    return [c["verdict"] for c in receipt["claims"]]


def test_one_email_cannot_prove_two_claims():
    receipt = run(["report", "report"], snap(mail("m1")))
    assert verdicts(receipt) == ["cannot_tell", "cannot_tell"]
    assert receipt["unclaimed_changes"] == []


def test_two_emails_prove_two_claims():
    assert verdicts(run(["report", "report"], snap(mail("m1"), mail("m2")))) == ["verified"] * 2


def test_overlapping_claims_are_assigned_separate_records():
    after = snap(mail("m1", "Q4 report"), mail("m2", "report draft"))
    assert verdicts(run(["report", "Q4 report"], after)) == ["verified", "verified"]


def test_unrelated_claim_is_not_affected_by_a_conflict():
    after = snap(mail("m1"), mail("m2", "Invoice"))
    got = verdicts(run(["report", "report", "Invoice"], after))
    assert got == ["cannot_tell", "cannot_tell", "verified"]


def test_sent_draft_is_labelled_not_hidden():
    changes = find_unclaimed_changes(snap(mail("d1", folder="draft")), snap(mail("m1")), None)
    removed = [c.to_dict() for c in changes if c.change.change_type == "removed"]
    assert removed[0]["likely_sent_as"] == "m1"


def test_ambiguous_drafts_are_not_labelled():
    before = snap(mail("d1", folder="draft"), mail("d2", folder="draft"))
    changes = find_unclaimed_changes(before, snap(mail("m1")), None)
    assert not any("likely_sent_as" in c.to_dict() for c in changes)


def test_missing_agent_log_is_not_called_a_mismatch():
    before, after = snap(), snap(mail("m1"))
    assert len(diff(before, after).added) == 1
    assert find_unclaimed_changes(before, after, None)[0].attribution == "no_agent_log"
    assert find_unclaimed_changes(before, after, [])[0].attribution == "no_matching_agent_call"


def live_client(mailbox, repo, github_fails=False):
    def handler(slug, args):
        if slug.startswith("GITHUB"):
            if github_fails:
                return {"successful": False, "error": "down"}
            return {"successful": True, "data": list(repo)}
        label = args["label_ids"][0]
        found = [m for m in mailbox if label in m["labelIds"]]
        return {"successful": True, "data": {"messages": found}}

    return FakeToolClient(handler)


def live(github_fails=False):
    mailbox, repo, lines = [], [], []

    def act(_):
        headers = [{"name": "To", "value": "a@x.com"}, {"name": "Subject", "value": "Q4 report"}]
        mailbox.append({"messageId": "m1", "labelIds": ["SENT"], "payload": {"headers": headers}})
        repo.append({"id": 7, "title": "surprise", "state": "open", "labels": []})

    code = run_live(
        [["a@x.com", "Q4 report"]], ["login bug"],
        client=live_client(mailbox, repo, github_fails), wait=act, out=lines.append,
    )
    assert code == 0
    return json.loads(lines[-1])


def test_live_run_reports_each_claim_and_the_extra_change():
    receipt = live()
    assert verdicts(receipt) == ["verified", "contradicted"]
    assert [c["record_id"] for c in receipt["unclaimed_changes"]] == ["7"]
    assert receipt["not_checked"] == []


def test_one_app_failing_does_not_guess_or_hide_it():
    receipt = live(github_fails=True)
    assert verdicts(receipt) == ["verified", "cannot_tell"]
    assert receipt["not_checked"] == ["issues"]


PAGE = ("Permission is hereby granted, free of charge, to any person obtaining a copy "
        "of this software and associated documentation files, to deal in the Software "
        "without restriction, including without limitation the rights to use and copy.")


def cited(quote):
    return ["https://x.test/licence", quote]


def test_a_cited_page_joins_the_same_receipt(tmp_path):
    mailbox, lines, saved = [], [], tmp_path / "receipt.json"

    def act(_):
        headers = [{"name": "To", "value": "a@x.com"}, {"name": "Subject", "value": "Q4 report"}]
        mailbox.append({"messageId": "m1", "labelIds": ["SENT"], "payload": {"headers": headers}})

    code = run_live(
        [["a@x.com", "Q4 report"]],
        sources=[cited("to any company obtaining a copy")],
        save=saved, client=live_client(mailbox, [], False), wait=act, out=lines.append,
        fetch=lambda url, key: PAGE, env={"TAVILY_API_KEY": "k"},
    )
    receipt = json.loads(saved.read_text(encoding="utf-8"))
    assert code == 0 and verdicts(receipt) == ["verified", "contradicted"]
    assert "any person obtaining" in receipt["claims"][1]["closest_text"]


def test_cited_pages_alone_read_no_app():
    lines = []

    def never(_):
        raise AssertionError("nothing to wait for")

    assert run_live(sources=[cited("to any person obtaining a copy")], wait=never,
                    out=lines.append, fetch=lambda url, key: PAGE,
                    env={"TAVILY_API_KEY": "k"}) == 0
    receipt = json.loads(lines[-1])
    assert verdicts(receipt) == ["verified"]
    assert "unclaimed_changes" not in receipt and "not_checked" not in receipt


def test_a_missing_tavily_key_stops_before_anyone_acts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def never(_):
        raise AssertionError("must not ask the user to act")

    lines = []
    assert run_live([["a@x.com", "Q4"]], sources=[cited("one two three four")],
                    client=live_client([], [], False), wait=never, out=lines.append,
                    env={}) == 2
    assert "TAVILY_API_KEY" in lines[-1]
    assert run_live(sources=[["file:///etc/passwd", "one two three four"]],
                    wait=never, out=lines.append, env={"TAVILY_API_KEY": "k"}) == 2


def test_a_slow_app_is_not_called_contradicted(monkeypatch):
    from receipts import settle
    mailbox, lines, waited = [], [], []
    headers = [{"name": "To", "value": "a@x.com"}, {"name": "Subject", "value": "Q4 report"}]

    def appear(seconds):
        waited.append(seconds)
        mailbox.append({"messageId": "m1", "labelIds": ["SENT"], "payload": {"headers": headers}})

    monkeypatch.setattr(settle, "pause", appear)
    assert run_live([["a@x.com", "Q4 report"]], client=live_client(mailbox, [], False),
                    wait=lambda _: None, out=lines.append) == 0
    assert verdicts(json.loads(lines[-1])) == ["verified"] and waited == [20]
