import json

import pytest

from receipts import Snapshot
from receipts.ceiling import answer_key_facts, ceiling
from receipts.compiler import CompileError
from receipts.model_client import FakeModelClient, ModelError
from receipts.request_check import Fact, as_modification, check_request
from receipts.request_compiler import build_request_messages, compile_request
from receipts.request_eval import evaluate, receipts_system
from receipts.tau2_data import load_products, load_runs

PAID = {"transaction_type": "payment", "amount": 10.0, "payment_method_id": "card_1"}


def _order(**changes):
    order = {"id": "#W1", "order_id": "#W1", "user_id": "u1", "status": "pending",
             "items": [{"item_id": "i1", "product_id": "p1", "name": "Lamp",
                        "price": 10.0, "options": {}}],
             "payment_history": [PAID], "address.city": "Pune"}
    order.update(changes)
    return order


def _state(*orders):
    return Snapshot("t", "t", {"orders": list(orders), "users": []})


def _fact(field, value, record="#W1"):
    return Fact("orders", record, field, value)


BEFORE = _state(_order())
CANCEL = [_fact("status", "cancelled"), _fact("cancel_reason", "no longer needed")]
REFUND = {**PAID, "transaction_type": "refund"}
CANCELLED = _state(_order(status="cancelled", cancel_reason="no longer needed",
                          payment_history=[PAID, REFUND]))
MOVED = _state(_order(**{"address.city": "Delhi"}))


def test_asked_and_done_is_verified_and_side_effects_are_listed():
    receipt = check_request(CANCEL, BEFORE, CANCELLED)
    assert receipt["verdict"] == "verified"
    assert receipt["side_effects"] == [
        {"collection": "orders", "id": "#W1", "field": "payment_history"}]


def test_cancelling_when_a_change_was_asked_is_contradicted():
    receipt = check_request([_fact("address.city", "Delhi")], BEFORE, CANCELLED)
    assert receipt["verdict"] == "contradicted"
    assert [e["field"] for e in receipt["not_met"]] == ["address.city"]
    assert {e["field"] for e in receipt["unexpected"]} == {"status", "cancel_reason"}


def test_nothing_done_is_contradicted_and_nothing_asked_is_cannot_tell():
    assert check_request(CANCEL, BEFORE, BEFORE)["verdict"] == "contradicted"
    for facts in ([], [_fact("status", "pending")]):
        assert check_request(facts, BEFORE, BEFORE)["verdict"] == "cannot_tell"
    assert check_request([], BEFORE, MOVED)["verdict"] == "contradicted"


def test_refund_to_the_wrong_method_is_seen_when_asked():
    paid_by_gift = {**REFUND, "payment_method_id": "gift_9"}
    after = _state(_order(payment_history=[PAID, paid_by_gift]))
    assert check_request([_fact("new_payment_method", "card_1")], BEFORE, after)[
        "verdict"] == "contradicted"
    assert check_request([_fact("new_payment_method", "gift_9")], BEFORE, after)[
        "verdict"] == "verified"


@pytest.mark.parametrize(
    "facts",
    [
        None,
        [_fact("status", "cancelled", record="#W9")],
        [_fact("payment_history", "x")],
        [_fact("colour", "red")],
        [_fact("status", 3)],
        [_fact("status", "cancelled"), _fact("status", "pending")],
    ],
)
def test_facts_that_cannot_be_compared_give_cannot_tell(facts):
    assert check_request(facts, BEFORE, CANCELLED)["verdict"] == "cannot_tell"


def test_unclear_request_gives_cannot_tell_but_still_shows_differences():
    receipt = check_request([], BEFORE, MOVED, unclear=["which order?"])
    assert receipt["verdict"] == "cannot_tell" and receipt["unexpected"]


def test_a_missing_change_is_contradicted_even_if_something_else_is_unclear():
    receipt = check_request([_fact("address.city", "Delhi")], BEFORE, BEFORE,
                            unclear=["which payment method?"])
    assert receipt["verdict"] == "contradicted" and receipt["unclear"]


def test_no_second_address_line_is_the_same_as_an_empty_one():
    before = _state(_order(**{"address.address2": "Apt 1"}))
    after = _state(_order(**{"address.address2": ""}))
    assert check_request([_fact("address.address2", None)], before, after)[
        "verdict"] == "verified"


TALK = [{"role": "user", "text": "Cancel #W1, I no longer need it."},
        {"role": "assistant", "tool": "cancel_pending_order", "arguments": {"x": "SECRETCALL"}},
        {"role": "assistant", "text": "Done, AGENTWORDS."}]
PRODUCTS = {"p1": {"name": "Lamp", "variants": {}}, "p2": {"name": "Unrelated", "variants": {}}}


def _swap(old=("i1",), new=("i9",)):
    return [_fact("status", "exchange requested"), _fact("exchange_items", list(old)),
            _fact("exchange_new_items", list(new)),
            _fact("exchange_payment_method_id", "card_1")]


def _holding(item_id, **changes):
    item = {"item_id": item_id, "product_id": "p1", "name": "Lamp", "price": 10.0,
            "options": {}}
    return _state(_order(items=[item], **changes))


def test_an_exchange_asked_of_a_pending_order_means_changing_its_items():
    paid = {**PAID, "payment_method_id": "card_1", "amount": 2.0}
    done = _holding("i9", status="pending (item modified)", payment_history=[PAID, paid])
    assert check_request(_swap(), BEFORE, done)["verdict"] == "verified"
    assert check_request(_swap(), BEFORE, BEFORE)["verdict"] == "contradicted"
    assert check_request(_swap(new=["i8"]), BEFORE, done)["verdict"] == "contradicted"


@pytest.mark.parametrize(
    "facts",
    [
        _swap(old=["i7"]),
        _swap(new=["i9", "i8"]),
        _swap(new=[9]),
        _swap() + [_fact("exchange_items", ["i7"])],
    ],
)
def test_an_exchange_that_does_not_add_up_is_left_as_it_was(facts):
    assert as_modification(facts, BEFORE) == facts


def test_a_delivered_order_is_still_exchanged():
    assert as_modification(_swap(), _state(_order(status="delivered"))) == _swap()


def _compiles(payload, **kwargs):
    model = FakeModelClient(lambda m: json.dumps(payload))
    return compile_request(TALK, BEFORE, PRODUCTS, model, **kwargs)


def test_compiler_never_sees_tool_calls_and_can_drop_the_agent():
    text = build_request_messages(TALK, BEFORE, PRODUCTS)[1]["content"]
    assert "SECRETCALL" not in text and "Unrelated" not in text and "AGENTWORDS" in text
    text = build_request_messages(TALK, BEFORE, PRODUCTS, include_agent=False)[1]["content"]
    assert "AGENTWORDS" not in text


def test_compiler_returns_facts_and_refuses_invented_values():
    row = {"collection": "orders", "id": "#W1", "field": "status", "value": "cancelled"}
    assert _compiles({"facts": [row]}).facts == [_fact("status", "cancelled")]
    for bad in (
        {**row, "field": "address.city", "value": "Atlantis"},
        {**row, "id": "#W9"},
        {**row, "extra": 1},
        {**row, "id": ["#W1"]},
    ):
        with pytest.raises(CompileError):
            _compiles({"facts": [bad]})


def test_evaluation_counts_and_stops_when_the_model_is_down():
    runs, products = load_runs()[:6], load_products()
    lines = []
    empty = FakeModelClient(lambda m: '{"facts": []}')
    counts = evaluate(runs, receipts_system(products, empty), out=lines.append)
    assert counts["scored"] == 6 and counts["false_verified"] == 0

    def down(messages):
        raise ModelError("HTTP 402")

    counts = evaluate(runs, receipts_system(products, FakeModelClient(down)), out=lines.append)
    assert (counts["scored"], counts["no_reply"]) == (0, 3)


def test_ceiling_on_dev_runs():
    result = ceiling(load_runs())
    assert (result["wrong_end_state"], result["caught"]) == (44, 44)
    assert (result["right_end_state"], result["false_alarms"]) == (156, 0)


def test_every_item_an_answer_needs_is_in_the_prompt():
    # If the right item id were missing, no model could state the fact.
    products = load_products()
    for run in load_runs():
        text = build_request_messages(run.conversation, run.before, products)[1]["content"]
        for fact in answer_key_facts(run):
            if fact.field in ("item_ids", "exchange_new_items"):
                assert all(f'"{item}"' in text for item in fact.value), run.run_id
