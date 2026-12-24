"""Check admission gate against claim witness, mutant, and variant test cases."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterator

from receipts.claims import Claim, EmailSentClaim, build_test_cases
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


def _allowed_values(claim: Claim) -> dict[str, set[str]]:
    """Values a check may compare each field with: the claim's own, or a fixed enum."""
    if isinstance(claim, EmailSentClaim):
        allowed = {
            "folder": {"draft", "sent", "inbox"},
            "to": {claim.to},
            "subject": {claim.subject_contains},
        }
    else:
        allowed = {
            "repo": {claim.repo},
            "title": {claim.title_contains},
            "labels": set(claim.labels),
            "state": {"open", "closed"},
        }
    return {field: {v.casefold() for v in values} for field, values in allowed.items()}


def _predicates(check: dict[str, Any]) -> Iterator[dict[str, Any]]:
    yield from check.get("where", [])
    yield from check.get("require", [])
    for sub in check.get("checks", []):
        yield from _predicates(sub)
    if "check" in check:
        yield from _predicates(check["check"])


def ungrounded_values(check: dict[str, Any], claim: Claim) -> list[str]:
    """Predicates of a valid check that compare with a value the claim never gave.

    Test cases cannot catch an extra branch keyed on an invented value, because
    no case contains that value. This rule does.
    """
    allowed = _allowed_values(claim)
    return [
        f"{p['field']}={p['value']!r}"
        for p in _predicates(check)
        if not isinstance(p["value"], str)
        or p["value"].casefold() not in allowed.get(p["field"], set())
    ]


MAX_DEPTH = 6
MAX_COUNT = 2


def _nodes(check: dict[str, Any], depth: int = 1) -> Iterator[tuple[dict[str, Any], int]]:
    yield check, depth
    for sub in check.get("checks", []):
        yield from _nodes(sub, depth + 1)
    if "check" in check:
        yield from _nodes(check["check"], depth + 1)


def broken_rules(check: dict[str, Any], claim: Claim) -> list[str]:
    """Shapes that could hide behaviour from a finite set of test states."""
    collection = "emails" if isinstance(claim, EmailSentClaim) else "issues"
    broken: set[str] = set()
    for node, _depth in _nodes(check):
        # Another app's records say nothing about this claim.
        if node.get("collection", collection) != collection:
            broken.add("reads_other_collection")
        # A claim carries no numbers, so a large one was invented.
        if any(node.get(key, 0) > MAX_COUNT for key in ("eq", "gte", "lte")):
            broken.add("invented_number")
        # not(and(not a, not b)) is an "or" in disguise.
        if node["op"] == "not" and node["check"]["op"] != "exists":
            broken.add("negated_group")
        # An extra "or" branch can stay false on every test state and still fire
        # on real data. Neither claim type needs "or".
        if node["op"] == "or":
            broken.add("uses_or")
    return sorted(broken)


def _parts(check: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """The conditions joined by "and", at any depth."""
    if check["op"] == "and":
        for sub in check["checks"]:
            yield from _parts(sub)
    else:
        yield check


def gate(check: Any, claim: Claim) -> GateResult:
    """Admit a check only if it passes witness & variants and fails all mutants."""
    try:
        validate_check(check)
        if max(depth for _node, depth in _nodes(check)) > MAX_DEPTH:
            raise CheckError(f"Check is nested more than {MAX_DEPTH} levels")
    except (CheckError, RecursionError) as exc:
        return GateResult(admitted=False, failed_cases=["invalid_check"], error=str(exc))

    cases = build_test_cases(claim)
    failed = [
        tc.name for tc in cases if evaluate(check, tc.before, tc.after) != tc.expected
    ]
    # Parts that each prove half can pass together while no single record did
    # what was claimed. One part must pass alone; the rest can only be stricter.
    if not failed and not any(
        all(evaluate(part, tc.before, tc.after) == tc.expected for tc in cases)
        for part in _parts(check)
    ):
        failed.append("split_evidence")

    error = None
    invented = ungrounded_values(check, claim)
    if invented:
        failed.append("ungrounded_value")
        error = f"Values not taken from the claim: {', '.join(invented)}"
    failed.extend(broken_rules(check, claim))

    return GateResult(admitted=len(failed) == 0, failed_cases=failed, error=error)
