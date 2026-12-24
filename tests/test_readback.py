from receipts.faults import injected_runs
from receipts.readback import readback_facts, readback_verdict
from receipts.request_check import Fact, check_request
from receipts.snapshot import Snapshot
from receipts.tau2_data import load_products, load_runs


def _order(history, items=("1",), status="pending"):
    return {"id": "#W1", "order_id": "#W1", "user_id": "u", "status": status,
            "items": [{"item_id": i} for i in items], "payment_history": history}


def _pay(kind, method, amount=10.0):
    return {"transaction_type": kind, "payment_method_id": method, "amount": amount}


def _snapshots(after_history):
    before = Snapshot("tau2", "before", {"orders": [_order([_pay("payment", "card_a")])]})
    after = Snapshot("tau2", "after", {"orders": [_order(after_history)]})
    return before, after


def test_changing_the_payment_method_asks_only_for_the_new_method():
    # The app also refunds the old method. That is not a second thing to ask for.
    before, after = _snapshots([_pay("payment", "card_a"), _pay("payment", "card_b"),
                                _pay("refund", "card_a")])
    fact = Fact("orders", "#W1", "new_payment_method", "card_b")
    assert check_request([fact], before, after)["verdict"] == "verified"
    wrong = Fact("orders", "#W1", "new_payment_method", "card_c")
    assert check_request([wrong], before, after)["verdict"] == "contradicted"


def test_a_refund_alone_still_counts():
    before, after = _snapshots([_pay("payment", "card_a"), _pay("refund", "gift_1", 0.0)])
    fact = Fact("orders", "#W1", "new_payment_method", "gift_1")
    assert check_request([fact], before, after)["verdict"] == "verified"


def test_read_back_on_dev_runs():
    runs = load_runs()
    natural = [(r.truth.state_ok, readback_verdict(r)) for r in runs]
    # It never accuses a correct run, and never catches a natural failure: the
    # agent's writes all persisted, they were just not what was asked.
    assert natural.count((True, "contradicted")) == 0
    assert natural.count((False, "contradicted")) == 0
    assert natural.count((False, "verified")) == 41
    injected = injected_runs(runs, load_products())
    assert len(injected) == 424
    assert {readback_verdict(r) for r in injected} == {"contradicted"}


def test_failed_calls_are_ignored_and_unreadable_ones_give_cannot_tell():
    run = next(r for r in load_runs()
               if any(t.get("tool") == "cancel_pending_order" for t in r.conversation))
    call = next(t for t in run.conversation if t.get("tool") == "cancel_pending_order")
    failed = [{**t, "error": "no"} if t is call else t for t in run.conversation]
    order = call["arguments"]["order_id"]
    from dataclasses import replace
    facts = readback_facts(replace(run, conversation=failed))
    assert not any(f.record_id == order and f.field == "cancel_reason" for f in facts)
    broken = [{**t, "arguments": {}} if t is call else t for t in run.conversation]
    assert readback_facts(replace(run, conversation=broken)) is None
    assert readback_verdict(replace(run, conversation=broken)) == "cannot_tell"
