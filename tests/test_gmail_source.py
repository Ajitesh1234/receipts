import json

import pytest

from receipts.composio_client import FakeToolClient, ReadOnlyToolError
from receipts.gmail_source import GmailSnapshotSource
from receipts.live_gmail import run_live_gmail


def message(msg_id, label, to="Bot <Bot@X.com>", subject="Q4 report", cc=None):
    headers = [{"name": "To", "value": to}, {"name": "Subject", "value": subject}]
    if cc:
        headers.append({"name": "Cc", "value": cc})
    return {"messageId": msg_id, "labelIds": [label], "payload": {"headers": headers}}


def client_for(mailbox, skip=()):
    """Fake GMAIL_FETCH_EMAILS over a mutable list; `skip` ids lack details."""

    def handler(slug, args):
        label = args["label_ids"][0]
        found = [m for m in mailbox if label in m["labelIds"]]
        if args["ids_only"]:
            found = [{"messageId": m["messageId"]} for m in found]
        else:
            found = [m for m in found if m["messageId"] not in skip]
        return {"successful": True, "data": {"messages": found}}

    return FakeToolClient(handler)


def verdict_after(mailbox, change, skip=()):
    lines = []
    run_live_gmail(
        "bot@x.com",
        "q4 report",
        client=client_for(mailbox, skip),
        wait=lambda _: change(mailbox),
        out=lines.append,
    )
    return json.loads(lines[-1])["verdict"]


def test_sent_email_is_verified():
    assert verdict_after([], lambda box: box.append(message("m1", "SENT"))) == "verified"


def test_draft_only_is_contradicted():
    assert verdict_after([], lambda box: box.append(message("m1", "DRAFT"))) == "contradicted"


def test_old_sent_email_is_contradicted():
    assert verdict_after([message("m1", "SENT")], lambda box: None) == "contradicted"


def test_skipped_old_email_cannot_look_new():
    mailbox = [message("m1", "SENT")]
    lines = []
    code = run_live_gmail(
        "bot@x.com", "q4", client=client_for(mailbox, skip={"m1"}),
        wait=lambda _: None, out=lines.append,
    )
    assert code == 2
    assert "listed but not returned" in lines[0]


def test_skip_in_second_snapshot_is_cannot_tell():
    mailbox = []
    skip = set()

    def send(box):
        box.append(message("m1", "SENT"))
        skip.add("m1")

    assert verdict_after(mailbox, send, skip) == "cannot_tell"


def test_headers_are_normalised():
    mailbox = [
        message("m1", "SENT", to='"Doe, Jane" <jane@x.com>, b@x.com',
                subject="=?utf-8?q?Caf=C3=A9?=", cc="C <c@x.com>")
    ]
    record = GmailSnapshotSource(client_for(mailbox)).take_snapshot().records("emails")[0]
    assert record["to"] == ["jane@x.com", "b@x.com"]
    assert record["cc"] == ["c@x.com"]
    assert record["subject"] == "Caf\u00e9"
    assert record["folder"] == "sent"


@pytest.mark.parametrize(
    "response",
    [
        {"successful": False, "error": "boom"},
        {"successful": True, "data": {"response_data": []}},
        {"successful": True, "data": {"resultSizeEstimate": 3}},
        {"successful": True, "data": {"messages": [{"messageId": "m1"}]}},
    ],
)
def test_bad_responses_give_no_emails(response):
    snapshot = GmailSnapshotSource(FakeToolClient(lambda s, a: response)).take_snapshot()
    assert not snapshot.has_collection("emails")
    assert snapshot.errors["emails"]


def test_empty_mailbox_is_an_empty_collection():
    client = FakeToolClient(lambda s, a: {"successful": True, "data": {"resultSizeEstimate": 0}})
    assert GmailSnapshotSource(client).take_snapshot().records("emails") == []


def test_pagination_reads_every_page():
    def handler(slug, args):
        if args["label_ids"] == ["DRAFT"]:
            return {"successful": True, "data": {"messages": []}}
        second = args.get("page_token") == "p2"
        item = message("m2" if second else "m1", "SENT")
        data = {"messages": [item], "nextPageToken": None if second else "p2"}
        return {"successful": True, "data": data}

    snapshot = GmailSnapshotSource(FakeToolClient(handler)).take_snapshot()
    assert [r["id"] for r in snapshot.records("emails")] == ["m1", "m2"]


def test_sending_is_not_allowed():
    with pytest.raises(ReadOnlyToolError):
        FakeToolClient(lambda s, a: {}).execute_read("GMAIL_SEND_EMAIL", {})
