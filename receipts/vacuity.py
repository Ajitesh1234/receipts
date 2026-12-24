"""Measure how often AI-written checks fail to separate right from wrong states."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import product
import json
from pathlib import Path
from typing import Callable

from receipts.claims import Claim, build_test_cases, email_sent, issue_created
from receipts.composio_client import ConfigError
from receipts.github_source import DEFAULT_TESTBED_REPO
from receipts.model_client import (
    ModelClient,
    ModelError,
    RecordingModelClient,
    TokenFactoryClient,
)
from receipts.writer import PROMPT_VERSION, WrittenCheck, write_check

# Nebius list prices in USD per million tokens, noted 23 Dec 2026.
_INPUT_PRICE, _OUTPUT_PRICE = 0.30, 0.90
_MAX_FAILURES_IN_A_ROW = 3

_RECIPIENTS = ("alice@example.com", "ops.team@example.org", "r.kumar@example.net",
               "Billing@Example.com", "sam+reports@example.co.in")
_SUBJECTS = ("Q4 report", "Budget", "Invoice #2041 - overdue", "Re: launch plan", "standup")
_TITLES = ("login bug", "Payment page crashes on submit", "Add dark mode",
           "500 error: /api/orders", "typo")
_LABELS: tuple[tuple[str, ...], ...] = (
    (), ("bug",), ("enhancement",), ("bug", "urgent"), ("docs", "good first issue"))


def claim_set(n: int) -> list[Claim]:
    """Up to 50 distinct claims, alternating email and issue. Same every run."""
    emails = [email_sent(to, s) for to, s in product(_RECIPIENTS, _SUBJECTS)]
    issues = [
        issue_created(DEFAULT_TESTBED_REPO, t, labels)
        for t, labels in product(_TITLES, _LABELS)
    ]
    return [claim for pair in zip(emails, issues) for claim in pair][:n]


@dataclass(frozen=True)
class Outcome:
    admitted: bool
    unusable: bool          # not a valid check at all
    cannot_fail: bool       # true on every state we built, right or wrong
    accepts_wrong: bool     # true on at least one broken state
    rejects_right: bool     # false on at least one correct state
    ungrounded: bool        # compares with an invented value
    breaks_rule: bool       # has a shape the gate refuses


def classify(written: WrittenCheck) -> Outcome:
    failed = set(written.gate_result.failed_cases)
    unusable = bool(failed & {"unusable_reply", "invalid_check"})
    cases = build_test_cases(written.claim)
    mutants = {c.name for c in cases if c.kind == "mutant"}
    right = {c.name for c in cases if c.kind != "mutant"}
    return Outcome(
        admitted=written.gate_result.admitted,
        unusable=unusable,
        cannot_fail=not unusable and mutants <= failed and not right & failed,
        accepts_wrong=bool(mutants & failed),
        rejects_right=bool(right & failed),
        ungrounded="ungrounded_value" in failed,
        breaks_rule=bool(
            failed
            & {"reads_other_collection", "invented_number", "negated_group", "uses_or", "split_evidence"}
        ),
    )


def measure(
    claims: list[Claim], model: ModelClient, out: Callable[[str], object] = print
) -> list[WrittenCheck]:
    """Write one check per claim. API failures are left out of the results."""
    written: list[WrittenCheck] = []
    failures = 0
    for number, claim in enumerate(claims, 1):
        try:
            result = write_check(claim, model)
        except ModelError as exc:
            out(f"[{number}/{len(claims)}] no reply: {exc}")
            failures += 1
            if failures >= _MAX_FAILURES_IN_A_ROW:
                out("Stopping after three failures in a row.")
                break
            continue
        failures = 0
        state = "admitted" if result.gate_result.admitted else "rejected"
        out(f"[{number}/{len(claims)}] {claim.type}: {state}")
        written.append(result)
    return written


def summarize(written: list[WrittenCheck], asked: int) -> str:
    total = len(written)
    lines = [f"Checks written: {total} of {asked} asked (prompt {PROMPT_VERSION})"]
    if not total:
        return "\n".join(lines + ["No rates: nothing was measured."])
    outcomes = [classify(w) for w in written]

    def row(label: str, field: str) -> str:
        count = sum(getattr(o, field) for o in outcomes)
        return f"{label:<32}{count:>3}  ({100 * count / total:.0f}%)"

    lines += [
        row("Admitted by the gate", "admitted"),
        row("Not a valid check", "unusable"),
        row("Cannot fail", "cannot_fail"),
        row("Accepts a broken state", "accepts_wrong"),
        row("Rejects a correct state", "rejects_right"),
        row("Uses an invented value", "ungrounded"),
        row("Has a refused shape", "breaks_rule"),
        "Rows overlap. Admitted does not mean correct.",
    ]
    used = [(w.reply.prompt_tokens, w.reply.completion_tokens) for w in written]
    if all(p is not None and c is not None for p, c in used):
        sent, got = sum(p for p, _ in used), sum(c for _, c in used)
        cost = (sent * _INPUT_PRICE + got * _OUTPUT_PRICE) / 1_000_000
        lines.append(f"Tokens per check: {sent // total} in, {got // total} out")
        lines.append(f"Estimated cost of these checks: ${cost:.4f}")
    return "\n".join(lines)


def run_vacuity(
    n: int,
    *,
    model: ModelClient | None = None,
    record_dir: Path = Path("recordings"),
    out: Callable[[str], object] = print,
) -> int:
    claims = claim_set(n)
    if n < 1 or len(claims) < n:
        out("--n must be between 1 and 50")
        return 2
    if model is None:
        try:
            client = TokenFactoryClient.from_env()
        except ConfigError as exc:
            out(f"Could not start: {exc}")
            return 2
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = record_dir / f"vacuity-{stamp}.jsonl"
        model = RecordingModelClient(client, path)
        out(f"Recording replies to {path}")

    written = measure(claims, model, out)
    for item in written:
        if not item.gate_result.admitted:
            out(
                f"rejected {json.dumps(item.claim.to_dict(), ensure_ascii=False)}: "
                f"{', '.join(item.gate_result.failed_cases)}"
            )
    out(summarize(written, len(claims)))
    return 0 if len(written) == len(claims) else 1
