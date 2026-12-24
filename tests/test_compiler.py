import json

import pytest

from receipts.compiler import CompileError, compile_claims
from receipts.model_client import FakeModelClient

TASK = 'Email bob@x.com the "Q4 report" and open an issue "login bug" labelled bug.'
REPORT = "Done. I emailed bob@x.com, filed the issue and updated the sheet."
MAIL = {"type": "email_sent", "to": "bob@x.com", "subject_contains": "Q4 report"}
ISSUE = {"type": "issue_created", "title_contains": "login bug", "labels": ["bug"]}


def _compile(payload, task=TASK, report=REPORT):
    model = FakeModelClient(lambda messages: json.dumps(payload))
    return compile_claims(task, report, "o/r", model)


def test_typed_claims_and_unsupported_statements():
    result = _compile({"claims": [MAIL, ISSUE], "unsupported": ["updated the sheet"]})
    assert [c.type for c in result.claims] == ["email_sent", "issue_created"]
    assert result.claims[1].repo == "o/r"
    assert result.unsupported == ["updated the sheet"]


def test_duplicates_are_removed_even_with_different_case():
    again = {**MAIL, "subject_contains": "q4 REPORT"}
    assert len(_compile({"claims": [MAIL, again]}).claims) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {**MAIL, "to": "eve@evil.com"},          # invented recipient
        {**MAIL, "subject_contains": "Q3 report"},  # reworded subject
        {**MAIL, "to": "bob"},                   # not an address
        {**MAIL, "to": "bob@x.com."},            # sentence dot kept
        {**MAIL, "extra": 1},
        {"type": "file_deleted"},
        {**ISSUE, "labels": "bug"},
        {**ISSUE, "title_contains": "  "},
    ],
)
def test_claims_that_cannot_be_traced_or_parsed_are_listed_not_checked(bad):
    result = _compile({"claims": [bad]})
    assert result.claims == []
    assert result.unsupported[0].startswith("Not checked")


@pytest.mark.parametrize("payload", [{}, {"claims": {}}, {"claims": [], "verdict": "ok"}])
def test_wrong_reply_shape_gives_no_claims(payload):
    with pytest.raises(CompileError):
        _compile(payload)
