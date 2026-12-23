"""Receipt verification engine combining gate, interpreter, and unclaimed-change diffing."""

from __future__ import annotations

import json
from typing import Any, Literal, Sequence

from receipts.claims import Claim, EmailSentClaim, IssueCreatedClaim
from receipts.diff import find_unclaimed_changes
from receipts.gate import GateResult, gate
from receipts.interpreter import CheckError, evaluate_check
from receipts.snapshot import Snapshot

Verdict = Literal["verified", "contradicted", "cannot_tell"]


def claim_collection(claim: Claim) -> str | None:
    if isinstance(claim, EmailSentClaim):
        return "emails"
    if isinstance(claim, IssueCreatedClaim):
        return "issues"
    return None


def _verified_observation(claim: Claim) -> str:
    if isinstance(claim, EmailSentClaim):
        return "Observed matching email record in the Sent folder."
    if isinstance(claim, IssueCreatedClaim):
        return "Observed matching issue record in the issues collection."
    return "Observed matching state change in snapshots."


def build_receipt(
    claim: Claim | None,
    check: Any,
    before: Snapshot | None,
    after: Snapshot | None,
    tool_log: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Verify a claim against (before, after) snapshots and return a receipt dict."""
    snapshot_hashes = {
        "before": before.canonical_hash() if before is not None else None,
        "after": after.canonical_hash() if after is not None else None,
    }
    snapshot_times = {
        "before": before.taken_at if before is not None else None,
        "after": after.taken_at if after is not None else None,
    }

    if claim is None or before is None or after is None:
        unclaimed = (
            [c.to_dict() for c in find_unclaimed_changes(before, after, tool_log, ())]
            if before is not None and after is not None
            else []
        )
        return {
            "verdict": "cannot_tell",
            "observation": "Missing claim or snapshot data; cannot determine outcome.",
            "claim": claim.to_dict() if claim is not None else None,
            "matched_record_ids": [],
            "snapshot_hashes": snapshot_hashes,
            "snapshot_times": snapshot_times,
            "gate_result": GateResult(
                admitted=False,
                failed_cases=["missing_data"],
                error="Missing claim, before snapshot, or after snapshot",
            ).to_dict(),
            "unclaimed_changes": unclaimed,
            "warnings": [],
        }

    claim_col = claim_collection(claim)
    if claim_col is not None and (
        not before.has_collection(claim_col) or not after.has_collection(claim_col)
    ):
        missing_in = [
            side
            for side, snap in (("before", before), ("after", after))
            if not snap.has_collection(claim_col)
        ]
        reasons = [
            f"{side}: {snap.errors[claim_col]}"
            for side, snap in (("before", before), ("after", after))
            if not snap.has_collection(claim_col) and claim_col in snap.errors
        ]
        detail = f" ({'; '.join(reasons)})" if reasons else ""
        unclaimed = [
            c.to_dict() for c in find_unclaimed_changes(before, after, tool_log, ())
        ]
        return {
            "verdict": "cannot_tell",
            "observation": (
                f"Collection {claim_col!r} missing from {', '.join(missing_in)} snapshot{detail}; "
                "cannot determine outcome."
            ),
            "claim": claim.to_dict(),
            "matched_record_ids": [],
            "snapshot_hashes": snapshot_hashes,
            "snapshot_times": snapshot_times,
            "gate_result": GateResult(
                admitted=False,
                failed_cases=["missing_collection"],
                error=f"Missing collection {claim_col!r} in {', '.join(missing_in)}{detail}",
            ).to_dict(),
            "unclaimed_changes": unclaimed,
            "warnings": [],
        }

    gate_res = gate(check, claim)
    if not gate_res.admitted:
        unclaimed = [
            c.to_dict() for c in find_unclaimed_changes(before, after, tool_log, ())
        ]
        return {
            "verdict": "cannot_tell",
            "observation": "Check was invalid or rejected by the gate; cannot determine outcome.",
            "claim": claim.to_dict(),
            "matched_record_ids": [],
            "snapshot_hashes": snapshot_hashes,
            "snapshot_times": snapshot_times,
            "gate_result": gate_res.to_dict(),
            "unclaimed_changes": unclaimed,
            "warnings": [],
        }

    try:
        eval_res = evaluate_check(check, before, after)
    except CheckError as exc:
        unclaimed = [
            c.to_dict() for c in find_unclaimed_changes(before, after, tool_log, ())
        ]
        return {
            "verdict": "cannot_tell",
            "observation": "Check evaluation failed; cannot determine outcome.",
            "claim": claim.to_dict(),
            "matched_record_ids": [],
            "snapshot_hashes": snapshot_hashes,
            "snapshot_times": snapshot_times,
            "gate_result": GateResult(
                admitted=False, failed_cases=["invalid_check"], error=str(exc)
            ).to_dict(),
            "unclaimed_changes": unclaimed,
            "warnings": [],
        }

    if eval_res.passed:
        verdict: Verdict = "verified"
        observation = _verified_observation(claim)
        matched_ids = list(eval_res.matched_ids)
        accounted = list(eval_res.matched_records)
    else:
        verdict = "contradicted"
        observation = "No matching record transition observed in snapshots for the claim."
        matched_ids = []
        accounted = []

    warnings: list[str] = []
    if len(matched_ids) > 1:
        warnings.append(
            f"More than one matching record found ({len(matched_ids)}): {matched_ids}"
        )

    unclaimed = [
        c.to_dict()
        for c in find_unclaimed_changes(before, after, tool_log, accounted)
    ]

    return {
        "verdict": verdict,
        "observation": observation,
        "claim": claim.to_dict(),
        "matched_record_ids": matched_ids,
        "snapshot_hashes": snapshot_hashes,
        "snapshot_times": snapshot_times,
        "gate_result": gate_res.to_dict(),
        "unclaimed_changes": unclaimed,
        "warnings": warnings,
    }


def verify(
    claim: Claim | None,
    check: Any,
    before: Snapshot | None,
    after: Snapshot | None,
    tool_log: Sequence[dict[str, Any]] | None = None,
) -> str:
    """Verify a claim and return the receipt serialized as JSON."""
    receipt = build_receipt(claim, check, before, after, tool_log)
    return json.dumps(receipt, indent=2)
