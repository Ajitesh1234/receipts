import gzip
import json

import pytest

from receipts.diff import diff
from receipts.multi import build_run_receipt
from receipts.tau2_data import failure_summary, load_runs, split_of


@pytest.fixture(scope="module")
def runs():
    return load_runs(split="all")


def test_kept_records_agree_with_the_verdict_on_the_full_database(runs):
    # state_ok was computed over the whole database before records were cut down.
    for run in runs:
        same = not diff(run.after, run.truth.expected).all_changes
        assert same == run.truth.state_ok, run.run_id


def test_whole_set_counts(runs):
    assert failure_summary(runs) == {
        "runs": 456,
        "failed": 118,
        "failed_with_wrong_state": 102,
        "failed_with_right_state": 16,
        "nothing_changed_but_should_have": 13,
        "a_record_was_not_changed": 33,
        "a_record_was_changed_wrongly": 24,
        "right_records_wrong_values": 53,
    }


def test_split_is_fixed_and_keeps_each_task_on_one_side(runs):
    dev, heldout = load_runs(), load_runs(split="heldout")
    assert (len(dev), len(heldout)) == (200, 256)
    assert not {r.task_id for r in dev} & {r.task_id for r in heldout}
    assert split_of("0") == split_of("0")
    with pytest.raises(ValueError):
        load_runs(split="test")


def test_every_change_appears_as_unclaimed_and_truth_stays_out(runs):
    run = next(r for r in runs if not r.truth.state_ok and diff(r.before, r.after).all_changes)
    receipt = build_run_receipt([], run.before, run.after, run.tool_log)
    listed = {c["record_id"] for c in receipt["unclaimed_changes"]}
    assert listed == {c.record_id for c in diff(run.before, run.after).all_changes}
    assert receipt["not_checked"] == []
    assert "truth" not in json.dumps(receipt)


def test_loader_reads_a_small_file(tmp_path):
    order = {"id": "#W1", "status": "pending", "address.city": "Pune"}
    row = {
        "run_id": "r1", "task_id": "t1", "conversation": [], "tool_log": [],
        "before": {"orders": [order], "users": []},
        "after": {"orders": [order], "users": []},
        "truth": {"passed": False, "state_ok": False,
                  "expected": {"orders": [{**order, "status": "cancelled"}], "users": []}},
    }
    path = tmp_path / "one.jsonl.gz"
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    (run,) = load_runs(path, split="all")
    assert failure_summary([run])["nothing_changed_but_should_have"] == 1
    assert run.truth.expected.by_id("orders")["#W1"]["status"] == "cancelled"
    assert run.before.by_id("orders")["#W1"]["status"] == "pending"
