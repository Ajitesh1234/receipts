"""A reply with exactly the right facts must get through the reply reader."""

import json

import pytest

from receipts.ceiling import answer_key_facts
from receipts.compiler import CompileError
from receipts.model_client import FakeModelClient
from receipts.request_check import Fact, check_request
from receipts.request_compiler import compile_request
from receipts.tau2_data import load_products, load_runs


def _model(facts):
    rows = [{"collection": f.collection, "id": f.record_id, "field": f.field, "value": f.value}
            for f in facts]
    return FakeModelClient(lambda messages: json.dumps({"facts": rows, "unclear": []}))


@pytest.mark.parametrize("include_agent", [True, False])
def test_no_perfect_reply_is_refused(include_agent):
    products, verdicts = load_products(), []
    for run in load_runs():
        request = compile_request(run.conversation, run.before, products,
                                  _model(answer_key_facts(run)), include_agent)
        verdict = check_request(request.facts, run.before, run.after)["verdict"]
        assert verdict != ("contradicted" if run.truth.state_ok else "verified"), run.run_id
        verdicts.append(verdict)
    assert verdicts.count("contradicted") == 44


def _run(prefix):
    return next(r for r in load_runs() if r.run_id.startswith(prefix))


def test_a_state_code_needs_the_state_to_have_been_said():
    run = _run("93e63380")    # the customer says "New York"
    order = run.before.records("orders")[0]["id"]

    def state(code):
        return compile_request(run.conversation, run.before, load_products(),
                               _model([Fact("orders", order, "address.state", code)]), False)

    assert state("NY").facts[0].value == "NY"
    with pytest.raises(CompileError, match="not in the conversation"):
        state("AK")    # nobody said Alaska, and no record holds it


def test_a_list_of_only_some_items_is_a_bad_reply_not_a_failed_request():
    run = next(r for r in load_runs()
               if any(len(o["items"]) > 1 for o in r.before.records("orders")))
    order = next(o for o in run.before.records("orders") if len(o["items"]) > 1)
    fact = Fact("orders", order["id"], "item_ids", [order["items"][0]["item_id"]])
    assert check_request([fact], run.before, run.after)["verdict"] == "cannot_tell"
    with pytest.raises(CompileError, match="every item"):
        compile_request(run.conversation, run.before, load_products(), _model([fact]))
