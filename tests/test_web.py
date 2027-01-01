from pathlib import Path

from receipts.web_export import OUTPUT, render, scenarios


def test_the_page_shows_only_what_the_code_produces():
    assert OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n") == render()


def test_the_verdicts_on_the_page():
    verdicts = [[c[1] for c in s["checks"]] for s in scenarios()]
    assert verdicts == [["contradicted"], ["verified", "contradicted"], ["contradicted"],
                        ["rejected"]]


def test_the_page_never_builds_html_from_text():
    page = (Path(OUTPUT).parent / "index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in page and "textContent" in page


def test_every_scenario_says_what_is_not_real():
    for scenario in scenarios():
        assert scenario["note"]


def test_the_labelling_page_matches_the_code_and_names_neither_side():
    from receipts.web_export import LABEL_OUTPUT, label_items, render_labels
    assert LABEL_OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n") == render_labels()
    assert len(label_items()) == 44
    assert all(set(item) == {"talk", "a", "b"} for item in label_items())
    page = (Path(OUTPUT).parent / "label.html").read_text(encoding="utf-8")
    assert "innerHTML" not in page and "textContent" in page


def test_the_hand_labelled_numbers_quoted_are_the_saved_ones():
    from receipts.labels import label_path, load_labels
    saved = list(load_labels(label_path("dev")).values())
    right, wrong, unsure = (saved.count(v) for v in ("right", "wrong", "unsure"))
    sentence = (f"in {right} the customer got what they asked for, {wrong} were wrong "
                f"and {unsure} could not be decided")
    root = Path(OUTPUT).parent.parent
    assert sentence in (root / "README.md").read_text(encoding="utf-8")
    assert sentence in (root / "docs" / "index.html").read_text(encoding="utf-8")
