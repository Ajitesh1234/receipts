import json

import pytest

from receipts.judge import JudgeError, build_judge_messages, judge_system
from receipts.model_client import FakeModelClient
from receipts.request_eval import evaluate
from receipts.tau2_data import load_products, load_runs


@pytest.fixture(scope="module")
def data():
    return load_runs(), load_products()


def _says(verdict):
    return FakeModelClient(lambda m: json.dumps({"verdict": verdict, "reason": "r"}))


def test_only_the_state_judge_sees_the_changes_and_neither_sees_the_answers(data):
    runs, products = data
    run = next(r for r in runs if not r.truth.state_ok)
    for see_changes in (False, True):
        text = build_judge_messages(run, products, see_changes)[1]["content"]
        sent = json.loads(text)
        expected_keys = {"conversation", "records_before", "products"}
        assert set(sent) == expected_keys | ({"changes_made"} if see_changes else set())
        assert "state_ok" not in text and "truth" not in sent


def test_failed_tool_calls_are_marked_in_the_transcript(data):
    runs, _ = data
    assert any("error" in turn for run in runs for turn in run.conversation if "tool" in turn)


def test_judges_are_scored_like_receipts(data, tmp_path):
    runs, products = data
    wrong = sum(not r.truth.state_ok for r in runs)
    results = tmp_path / "v.jsonl"
    counts = evaluate(runs, judge_system(products, _says("verified"), True),
                      out=lambda line: None, results=results)
    assert (counts["false_verified"], counts["caught"]) == (wrong, 0)
    assert len(results.read_text().splitlines()) == len(runs)
    counts = evaluate(runs, judge_system(products, _says("contradicted"), False),
                      out=lambda line: None)
    assert (counts["caught"], counts["false_alarm"]) == (wrong, len(runs) - wrong)


def test_bad_judge_reply_is_cannot_tell(data):
    runs, products = data
    decide = judge_system(products, _says("pass"), False)
    with pytest.raises(JudgeError):
        decide(runs[0])
    counts = evaluate(runs[:2], decide, out=lambda line: None)
    assert (counts["cannot_tell"], counts["unusable_replies"]) == (2, 2)
