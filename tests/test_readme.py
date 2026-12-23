"""Documentation checks for README guarantees and caveats."""

from pathlib import Path

README_PATH = Path(__file__).parent.parent / "README.md"


def test_readme_states_passing_gate_does_not_prove_check_is_correct():
    text = README_PATH.read_text(encoding="utf-8").lower()
    assert "passing the gate does not prove a check is correct" in text
