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
