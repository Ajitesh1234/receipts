import hashlib

import pytest

from receipts.benchmark import select_runs
from receipts.catalogue import wrong_lines
from receipts.model_client import FakeModelClient, ModelCutOff
from receipts.readback import readback_verdict
from receipts.report import markdown, scores
from receipts.request_eval import receipts_system
from receipts.tau2_data import load_products, load_runs

PRODUCTS = load_products()


def corrupted():
    return [r for r in load_runs(split="dev") if wrong_lines(r.before, r.after, PRODUCTS)]


def test_the_shop_bug_is_seen_in_the_recorded_runs():
    runs = corrupted()
    assert len(runs) == 5
    assert sum(r.truth.state_ok for r in runs) == 4    # the benchmark passes these
    found = [f for r in runs for f in wrong_lines(r.before, r.after, PRODUCTS)]
    assert {f["field"] for f in found} == {"price", "options"}
    assert all(readback_verdict(r, PRODUCTS) == "contradicted" for r in runs)
    assert any(readback_verdict(r) == "verified" for r in runs)    # ids alone miss it


def row(run_id, ok, verdict, broken):
    return {"system": "receipts", "set": "natural", "run_id": run_id, "task_id": run_id,
            "fault": None, "state_ok": ok, "verdict": verdict, "cost_usd": 0.0,
            "app_error": broken}


def test_corrupted_runs_are_reported_apart():
    rows = [row("a", True, "verified", False), row("b", True, "contradicted", True)]
    assert scores(rows)["natural"]["receipts"]["false_alarm"]["n"] == 1
    assert scores(rows)["natural"]["receipts"]["false_alarm"]["hits"] == 0
    text = markdown(rows, {}, None, {})
    assert "## Runs where the shop saved a wrong record" in text
    assert "| receipts | 1 | 0 | 0 |" in text
    assert "## Natural runs, judged by hand" not in text


def test_disputed_keeps_only_runs_the_benchmark_calls_wrong():
    runs = select_runs("dev", PRODUCTS, disputed=True)
    assert len(runs) == 44
    assert all(not r.truth.state_ok and r.fault is None for r in runs)


def test_a_cut_off_reply_does_not_hide_a_wrong_record():
    def cut(messages):
        raise ModelCutOff("Reply was cut off at max_tokens")

    decide = receipts_system(PRODUCTS, FakeModelClient(cut))
    assert decide(corrupted()[0])[0] == "contradicted"
    clean = next(r for r in load_runs(split="dev") if not wrong_lines(r.before, r.after, PRODUCTS))
    with pytest.raises(ModelCutOff):
        decide(clean)
