import collections

import pytest

from receipts.ceiling import ceiling
from receipts.diff import diff
from receipts.faults import FAULTS, inject, injected_runs
from receipts.judge import build_judge_messages
from receipts.model_client import FakeModelClient
from receipts.request_compiler import build_request_messages
from receipts.request_eval import evaluate, receipts_system
from receipts.tau2_data import load_products, load_runs


@pytest.fixture(scope="module")
def data():
    runs, products = load_runs(), load_products()
    return runs, products, injected_runs(runs, products)


def test_every_injected_run_is_really_wrong_and_labelled(data):
    _, _, made = data
    for run in made:
        assert run.fault in FAULTS and run.truth.state_ok is False
        assert diff(run.after, run.truth.expected).all_changes, (run.run_id, run.fault)
    assert collections.Counter(r.fault for r in made) == {
        "silent_noop": 130, "partial_write": 103, "wrong_value": 111, "extra_change": 80}


def test_injection_is_repeatable_and_leaves_the_original_alone(data):
    runs, products, made = data
    before_counts = [len(diff(r.before, r.after).all_changes) for r in runs]
    again = injected_runs(runs, products)
    assert [(r.run_id, r.fault, r.after.to_dict()) for r in again] == [
        (r.run_id, r.fault, r.after.to_dict()) for r in made]
    assert [len(diff(r.before, r.after).all_changes) for r in runs] == before_counts
    assert all(r.fault is None for r in runs)


def test_only_systems_that_read_state_can_see_a_fault(data):
    runs, products, made = data
    originals = {r.run_id: r for r in runs}
    for run in made[:40]:
        original = originals[run.run_id]
        same = build_judge_messages(run, products, False)
        assert same == build_judge_messages(original, products, False)
        assert build_judge_messages(run, products, True) != build_judge_messages(
            original, products, True)
        # The model reading the request gets no hint of the fault either.
        assert build_request_messages(run.conversation, run.before, products) == (
            build_request_messages(original.conversation, original.before, products))


def test_runs_that_already_failed_are_not_used(data):
    runs, products, made = data
    failed_state = {r.run_id for r in runs if not r.truth.state_ok}
    assert not failed_state & {r.run_id for r in made}


def test_comparison_sees_every_injected_fault_with_perfect_facts(data):
    _, _, made = data
    result = ceiling(made)
    assert (result["caught"], result["wrong_end_state"]) == (424, 424)


def test_catches_are_counted_per_fault(data):
    _, products, made = data
    empty = receipts_system(products, FakeModelClient(lambda m: '{"facts": []}'))
    counts = evaluate(made[:30], empty, out=lambda line: None)
    for fault in FAULTS:
        assert counts.get(f"caught_{fault}", 0) <= counts.get(f"seen_{fault}", 0)
    assert sum(counts.get(f"seen_{f}", 0) for f in FAULTS) == 30


def test_a_fault_that_cannot_apply_gives_nothing(data):
    runs, products, _ = data
    untouched = next(r for r in runs if not diff(r.before, r.after).all_changes)
    assert inject(untouched, "silent_noop", products) is None
    with pytest.raises(KeyError):
        inject(untouched, "meteor", products)
