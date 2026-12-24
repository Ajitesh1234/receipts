from receipts.labels import load_labels, queue, run_label, show
from receipts.report import disagreements, markdown, relabel
from receipts.tau2_data import load_products, load_runs


def test_the_queue_mixes_equal_numbers_in_a_fixed_order():
    runs = load_runs()
    chosen = queue(runs)
    wrong = [r for r in chosen if not r.truth.state_ok]
    assert (len(chosen), len(wrong)) == (88, 44)
    assert [r.run_id for r in chosen] == [r.run_id for r in queue(list(reversed(runs)))]
    first = [r.truth.state_ok for r in chosen[:20]]
    assert True in first and False in first


def test_the_screen_shows_words_and_changes_but_no_answer():
    run = next(r for r in load_runs() if r.run_id.startswith("b8ae6b96"))
    text = show(run, load_products())
    assert "cheapest air purifier" in text and "$473.43" in text
    assert "item removed: Air Purifier" in text and "item added:" in text
    lowered = text.lower()
    assert "expected" not in lowered and "state_ok" not in lowered
    assert "modify_pending_order_items" not in text


def test_labels_are_saved_one_by_one_and_resume(tmp_path):
    path, lines = tmp_path / "dev.jsonl", []
    answers = iter(["maybe", "y", "asked for it", "n", "", "q"])
    run_label("dev", ask=lambda prompt: next(answers), out=lines.append, path=path)
    assert sorted(load_labels(path).values()) == ["right", "wrong"]
    answers = iter(["u", "", "q"])
    run_label("dev", ask=lambda prompt: next(answers), out=lines.append, path=path)
    assert len(load_labels(path)) == 3
    assert any("RUN 3 of 88" in str(line) for line in lines)


def test_ctrl_c_stops_cleanly(tmp_path):
    def interrupt(prompt):
        raise KeyboardInterrupt

    path = tmp_path / "dev.jsonl"
    assert run_label("dev", ask=interrupt, out=lambda line: None, path=path) == 0
    assert load_labels(path) == {}


def _row(run_id, state_ok, verdict, system="receipts"):
    return {"system": system, "set": "natural", "run_id": run_id, "task_id": run_id,
            "fault": None, "state_ok": state_ok, "verdict": verdict, "unusable": False,
            "cost_usd": 0.0}


def test_hand_labels_replace_the_benchmark_answer_in_their_own_table():
    rows = [_row("a", False, "verified"), _row("b", False, "contradicted"),
            _row("c", True, "verified"), _row("d", True, "verified")]
    labels = {"a": "right", "b": "wrong", "c": "unsure"}
    assert disagreements(rows, labels) == (1, 2)
    assert [(r["run_id"], r["state_ok"]) for r in relabel(rows, labels)] == [
        ("a", True), ("b", False)]
    text = markdown(rows, {}, None, labels)
    assert "judged by hand" in text and "disagreed with the benchmark on 1" in text
    assert "judged by hand" not in markdown(rows, {}, None, {})
