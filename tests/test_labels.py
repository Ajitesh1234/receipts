from receipts.labels import (
    differences, happened_is_a, load_labels, queue, run_label, show,
)
from receipts.report import disagreements, markdown, relabel
from receipts.tau2_data import load_products, load_runs


def test_only_disputed_runs_are_asked_in_a_fixed_order():
    runs = load_runs()
    chosen = queue(runs)
    assert len(chosen) == 44 and not any(r.truth.state_ok for r in chosen)
    assert [r.run_id for r in chosen] == [r.run_id for r in queue(list(reversed(runs)))]


def test_every_disputed_run_has_two_different_outcomes():
    products = load_products()
    for run in queue(load_runs()):
        happened, expected = differences(run, products)
        assert happened and expected and happened != expected, run.run_id


def test_neither_side_is_named_and_both_orders_occur():
    runs = queue(load_runs())
    run = next(r for r in runs if r.run_id.startswith("b8ae6b96"))
    text = show(run, load_products())
    assert "cheapest air purifier" in text and "$473.43" in text and "$489.5" in text
    for word in ("happened", "expected", "benchmark", "script", "modify_pending"):
        assert word not in text.lower().split("a:\n")[-1]
    assert "agent:" not in text and "agent:" in show(run, load_products(), full=True)
    assert {happened_is_a(r.run_id) for r in runs} == {True, False}


def test_choices_map_to_labels_whichever_side_they_are_on(tmp_path):
    path, lines = tmp_path / "dev.jsonl", []
    runs = queue(load_runs())
    first, second = runs[0], runs[1]
    pick = lambda run, happened: "a" if happened_is_a(run.run_id) == happened else "b"
    answers = iter(["zz", "m", pick(first, True), pick(second, False), "n", "u", "q"])
    run_label("dev", ask=lambda prompt: next(answers), out=lines.append, path=path)
    labels = load_labels(path)
    assert [labels[r.run_id] for r in runs[:4]] == ["right", "wrong", "wrong", "unsure"]
    answers = iter(["u", "q"])
    run_label("dev", ask=lambda prompt: next(answers), out=lines.append, path=path)
    assert len(load_labels(path)) == 5
    assert any("RUN 5 of 44" in str(line) for line in lines)


def test_redo_asks_one_task_again_and_the_new_answer_wins(tmp_path):
    runs = load_runs(split="dev")
    first = queue(runs)[0]
    same_task = [r for r in queue(runs) if r.task_id == first.task_id]
    path = tmp_path / "dev.jsonl"
    run_label("dev", ask=lambda p: "u", out=lambda line: None, path=path, redo={str(first.task_id)})
    asked = []
    run_label("dev", ask=lambda p: asked.append(p) or "n", out=lambda line: None,
              path=path, redo={str(first.task_id)})
    assert len(asked) == len(same_task)
    assert load_labels(path) == {r.run_id: "wrong" for r in same_task}
    assert run_label("dev", ask=lambda p: "q", out=lambda line: None, path=path,
                     redo={"no-such-task"}) == 2


def test_answers_from_the_earlier_tool_are_ignored(tmp_path):
    path = tmp_path / "dev.jsonl"
    path.write_text('{"run_id": "x", "label": "right", "note": ""}\nhalf a li')
    assert load_labels(path) == {}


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


def test_hand_labels_settle_disputes_and_keep_unread_right_runs():
    rows = [_row("a", False, "verified"), _row("b", False, "contradicted"),
            _row("c", False, "verified"), _row("d", True, "verified"),
            _row("e", False, "verified")]
    labels = {"a": "right", "b": "wrong", "c": "unsure"}
    assert disagreements(rows, labels) == (1, 2)
    assert [(r["run_id"], r["state_ok"]) for r in relabel(rows, labels)] == [
        ("a", True), ("b", False), ("d", True)]
    text = markdown(rows, {}, None, labels)
    assert "judged by hand" in text and "in 1 the customer got" in text
    assert relabel(rows, {}) == []
    assert "judged by hand" not in markdown(rows, {}, None, {})


def test_a_second_person_from_the_web_page_is_compared(tmp_path):
    from receipts.labels import import_answers, run_agreement
    runs = queue(load_runs(split="dev"))
    first = "".join("a" if happened_is_a(r.run_id) else "b" for r in runs)
    other = ("b" if first[0] == "a" else "a") + first[1:-1] + "-"
    lines = []
    assert import_answers(first, "dev", "x", lines.append, tmp_path / "dev.jsonl") == 0
    assert import_answers(other, "dev", "friend", lines.append,
                          tmp_path / "dev_friend.jsonl") == 0
    assert run_agreement("dev", lines.append, tmp_path) == 0
    assert "same answer on 42 of 43" in lines[-1] and "42 right, 1 wrong" in lines[-1]
    assert import_answers(first[:-1], "dev", "y", lines.append, tmp_path / "y.jsonl") == 2
    assert import_answers("z" * 44, "dev", "y", lines.append, tmp_path / "y.jsonl") == 2
    assert not (tmp_path / "y.jsonl").exists()


def test_kappa_is_zero_for_chance_agreement():
    from receipts.labels import agreement
    first = dict(zip("pqrs", ["right", "right", "wrong", "wrong"]))
    other = dict(zip("pqrs", ["right", "wrong", "right", "wrong"]))
    assert agreement(first, other) == {"decided_by_both": 4, "same": 2, "kappa": 0.0}
