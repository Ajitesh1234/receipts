"""Check admission gate against claim witness, mutant, and variant test cases."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from receipts.claims import Claim, build_test_cases
from receipts.interpreter import CheckError, evaluate, validate_check


@dataclass(frozen=True)
class GateResult:
    """Result of running a check through the claim's test-case gate."""

    admitted: bool
    failed_cases: list[str]
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "admitted": self.admitted,
            "failed_cases": list(self.failed_cases),
        }
        if self.error is not None:
            out["error"] = self.error
        return out


def gate(check: Any, claim: Claim) -> GateResult:
    """Admit a check only if it passes witness & variants and fails all mutants."""
    try:
        validate_check(check)
    except CheckError as exc:
        return GateResult(admitted=False, failed_cases=["invalid_check"], error=str(exc))

    failed: list[str] = []
    for tc in build_test_cases(claim):
        actual = evaluate(check, tc.before, tc.after)
        if actual != tc.expected:
            failed.append(tc.name)

    return GateResult(admitted=len(failed) == 0, failed_cases=failed)
