"""One receipt for several claims made in the same run."""

from __future__ import annotations

from typing import Any, Sequence

from receipts.claims import Claim
from receipts.diff import find_unclaimed_changes
from receipts.snapshot import LIVE_COLLECTIONS, Snapshot
from receipts.verify import build_receipt, claim_collection

_SHARED_KEYS = ("snapshot_hashes", "snapshot_times", "unclaimed_changes")


def _can_each_have_own(group: list[int], matches: dict[int, set]) -> bool:
    """True if every claim in the group can be given a different record."""
    owner: dict[tuple[str, str], int] = {}

    def assign(index: int, visited: set) -> bool:
        for record in sorted(matches[index]):
            if record in visited:
                continue
            visited.add(record)
            if record not in owner or assign(owner[record], visited):
                owner[record] = index
                return True
        return False

    return all(assign(index, set()) for index in group)


def _withdraw_shared_evidence(results: list[dict[str, Any]], matches: dict[int, set]) -> None:
    """One record supports one claim. Competing claims become cannot_tell."""
    pending = {i for i in matches if results[i]["verdict"] == "verified"}
    while pending:
        group = [pending.pop()]
        records = set(matches[group[0]])
        while True:
            linked = [i for i in pending if matches[i] & records]
            if not linked:
                break
            for i in linked:
                pending.remove(i)
                group.append(i)
                records |= matches[i]
        if not _can_each_have_own(group, matches):
            for i in group:
                results[i]["verdict"] = "cannot_tell"
                results[i]["observation"] = (
                    f"{len(group)} claims share {len(records)} matching record(s); "
                    "cannot tell which claim they support."
                )


def build_run_receipt(
    items: Sequence[tuple[Claim, Any]],
    before: Snapshot,
    after: Snapshot,
    tool_log: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Verify every (claim, check) pair against one before/after snapshot pair."""
    results: list[dict[str, Any]] = []
    matches: dict[int, set] = {}
    shared: dict[str, Any] = {}
    for index, (claim, check) in enumerate(items):
        receipt = build_receipt(claim, check, before, after, tool_log)
        shared = {key: receipt[key] for key in ("snapshot_hashes", "snapshot_times")}
        results.append({k: v for k, v in receipt.items() if k not in _SHARED_KEYS})
        matches[index] = {
            (claim_collection(claim), rec_id) for rec_id in receipt["matched_record_ids"]
        }

    _withdraw_shared_evidence(results, matches)

    accounted = set().union(*matches.values()) if matches else set()
    expected = {*before.collections, *before.errors, *after.collections, *after.errors}
    if expected & LIVE_COLLECTIONS:
        expected |= LIVE_COLLECTIONS
    return {
        "claims": results,
        "unclaimed_changes": [
            c.to_dict() for c in find_unclaimed_changes(before, after, tool_log, accounted)
        ],
        # An empty list above says nothing about collections that were not read.
        "not_checked": sorted(
            col
            for col in expected
            if not (before.has_collection(col) and after.has_collection(col))
        ),
        **shared,
    }
