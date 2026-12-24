import json

from receipts import Snapshot, email_sent, issue_created
from receipts.live_gmail import email_check
from receipts.model_client import FakeModelClient
from receipts.verify import build_receipt
from receipts.writer import build_writer_messages, write_check

CLAIM = email_sent("a@x.com", "Q4 report")


def _writes(text):
    return FakeModelClient(lambda messages: text)


def _snapshot(time, *emails):
    return Snapshot(source="t", taken_at=time, collections={"emails": list(emails)})


def _draft_only_receipt(check):
    draft = {"id": "d1", "folder": "draft", "to": ["a@x.com"], "cc": [],
             "subject": "Q4 report", "labels": []}
    return build_receipt(CLAIM, check, _snapshot("t0"), _snapshot("t1", draft))


def test_good_check_is_used():
    written = write_check(CLAIM, _writes(json.dumps(email_check(CLAIM))))
    assert written.gate_result.admitted
    assert _draft_only_receipt(written.check)["verdict"] == "contradicted"


def test_check_that_cannot_fail_is_thrown_out():
    lazy = {"op": "count", "collection": "emails", "scope": "any_after",
            "where": [], "gte": 0}
    written = write_check(CLAIM, _writes(json.dumps(lazy)))
    assert written.proposed == lazy and written.check is None
    assert _draft_only_receipt(written.check)["verdict"] == "cannot_tell"


def test_non_json_and_deeply_nested_replies_give_no_check():
    deep = '{"op":"not","check":' * 3000 + "{}" + "}" * 3000
    for text in ("I cannot do that", deep):
        written = write_check(CLAIM, _writes(text))
        assert written.check is None
        assert written.gate_result.failed_cases == ["unusable_reply"]


def test_writer_input_is_the_claim_and_field_names_only():
    model = _writes("{}")
    write_check(CLAIM, model)
    assert model.calls == [build_writer_messages(CLAIM)]
    user = model.calls[0][1]["content"]
    assert user.splitlines()[0] == "Collection: emails"
    assert user.splitlines()[-1] == "Claim: " + json.dumps(CLAIM.to_dict())
    assert len(user.splitlines()) == 3


def test_issue_claims_get_issue_fields():
    content = build_writer_messages(issue_created("o/r", "bug"))[1]["content"]
    assert "title (string)" in content and "subject" not in content
