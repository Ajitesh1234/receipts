import json

from receipts.claims import EmailSentClaim
from receipts.live_github import issue_check
from receipts.live_gmail import email_check
from receipts.model_client import FakeModelClient, ModelError
from receipts.vacuity import claim_set, classify, measure, run_vacuity, summarize
from receipts.writer import write_check


def test_fifty_distinct_claims_half_email_half_issue():
    claims = claim_set(50)
    assert len({json.dumps(c.to_dict()) for c in claims}) == 50
    assert sum(isinstance(c, EmailSentClaim) for c in claims) == 25


def test_ready_made_check_passes_the_gate_for_every_claim():
    from receipts.gate import gate

    for claim in claim_set(50):
        make = email_check if isinstance(claim, EmailSentClaim) else issue_check
        assert gate(make(claim), claim).admitted, claim


def _outcome(check):
    claim = claim_set(1)[0]
    return classify(write_check(claim, FakeModelClient(lambda m: json.dumps(check))))


def _count(**comparator):
    return {"op": "count", "collection": "emails", "scope": "any_after",
            "where": [], **comparator}


def test_cannot_fail_is_not_the_same_as_rejected():
    lazy = _outcome(_count(gte=0))
    assert lazy.cannot_fail and lazy.accepts_wrong and not lazy.rejects_right
    never = _outcome(_count(eq=999))
    assert not never.cannot_fail and never.rejects_right and not never.accepts_wrong


def test_stops_after_three_failures_and_reports_no_rates():
    calls = []

    def fail(messages):
        calls.append(1)
        raise ModelError("HTTP 402")

    lines = []
    written = measure(claim_set(10), FakeModelClient(fail), lines.append)
    assert written == [] and len(calls) == 3
    assert "No rates" in summarize(written, 10)


def test_run_reports_counts(tmp_path):
    lines = []
    model = FakeModelClient(lambda m: json.dumps(_count(gte=0)))
    assert run_vacuity(4, model=model, out=lines.append) == 0
    assert "Cannot fail" in lines[-1] and "2  (50%)" in lines[-1]
    assert run_vacuity(0, model=model, out=lines.append) == 2
