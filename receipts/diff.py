"""Snapshot diffing, agent tool-log correlation, and unclaimed change detection."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Iterable, Literal, Sequence

from receipts.snapshot import COLLECTION_FIELDS, Snapshot

ChangeType = Literal["added", "removed", "changed"]
AttributionLabel = Literal["matches_agent_call", "no_matching_agent_call", "no_agent_log"]


@dataclass(frozen=True)
class StateChange:
    """A single record-level difference between before and after snapshots."""

    collection: str
    record_id: str
    change_type: ChangeType
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    changed_fields: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "collection": self.collection,
            "record_id": self.record_id,
            "change_type": self.change_type,
        }
        if self.changed_fields:
            out["changed_fields"] = list(self.changed_fields)
        if self.before is not None:
            out["before"] = deepcopy(self.before)
        if self.after is not None:
            out["after"] = deepcopy(self.after)
        return out


@dataclass(frozen=True)
class SnapshotDiff:
    """Added, removed, and changed records between two snapshots."""

    added: list[StateChange]
    removed: list[StateChange]
    changed: list[StateChange]

    @property
    def all_changes(self) -> list[StateChange]:
        return [*self.added, *self.removed, *self.changed]

    def to_dict(self) -> dict[str, Any]:
        return {
            "added": [c.to_dict() for c in self.added],
            "removed": [c.to_dict() for c in self.removed],
            "changed": [c.to_dict() for c in self.changed],
        }


@dataclass(frozen=True)
class AnnotatedChange:
    """A state change labeled with tool-log correlation and unclaimed status."""

    change: StateChange
    attribution: AttributionLabel
    unclaimed: bool
    matching_calls: tuple[dict[str, Any], ...] = ()
    likely_sent_as: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.change.to_dict(),
            "attribution": self.attribution,
            "unclaimed": self.unclaimed,
            "matching_calls": [deepcopy(c) for c in self.matching_calls],
            **({"likely_sent_as": self.likely_sent_as} if self.likely_sent_as else {}),
        }


def diff(before: Snapshot, after: Snapshot) -> SnapshotDiff:
    """Compute added, removed, and changed records between before and after."""
    added: list[StateChange] = []
    removed: list[StateChange] = []
    changed: list[StateChange] = []

    for col in sorted(COLLECTION_FIELDS):
        if not (before.has_collection(col) and after.has_collection(col)):
            continue
        before_map = before.by_id(col)
        after_map = after.by_id(col)

        for rec_id in sorted(after_map.keys() - before_map.keys()):
            added.append(
                StateChange(
                    collection=col,
                    record_id=rec_id,
                    change_type="added",
                    before=None,
                    after=deepcopy(after_map[rec_id]),
                )
            )

        for rec_id in sorted(before_map.keys() - after_map.keys()):
            removed.append(
                StateChange(
                    collection=col,
                    record_id=rec_id,
                    change_type="removed",
                    before=deepcopy(before_map[rec_id]),
                    after=None,
                )
            )

        for rec_id in sorted(before_map.keys() & after_map.keys()):
            b_rec = before_map[rec_id]
            a_rec = after_map[rec_id]
            if b_rec != a_rec:
                all_keys = sorted(set(b_rec.keys()) | set(a_rec.keys()))
                diff_fields = tuple(
                    k for k in all_keys if b_rec.get(k) != a_rec.get(k)
                )
                changed.append(
                    StateChange(
                        collection=col,
                        record_id=rec_id,
                        change_type="changed",
                        before=deepcopy(b_rec),
                        after=deepcopy(a_rec),
                        changed_fields=diff_fields,
                    )
                )

    return SnapshotDiff(added=added, removed=removed, changed=changed)


def _likely_sent_drafts(snapshot_diff: SnapshotDiff) -> dict[str, str]:
    """Pair a removed draft with the one new sent mail that has the same headers.

    Gmail gives a sent message a new id. Equal recipients and subject make the
    link likely, not certain, so the change is labelled and still listed.
    """

    def group(changes: list[StateChange], side: str, folder: str) -> dict[tuple, list[str]]:
        found: dict[tuple, list[str]] = {}
        for ch in changes:
            record = getattr(ch, side)
            if ch.collection != "emails" or record.get("folder") != folder:
                continue
            key = (
                tuple(sorted(x.casefold() for x in record.get("to", []))),
                tuple(sorted(x.casefold() for x in record.get("cc", []))),
                record.get("subject", ""),
            )
            found.setdefault(key, []).append(ch.record_id)
        return found

    drafts = group(snapshot_diff.removed, "before", "draft")
    sent = group(snapshot_diff.added, "after", "sent")
    return {
        ids[0]: sent[key][0]
        for key, ids in drafts.items()
        if len(ids) == 1 and len(sent.get(key, [])) == 1
    }


def annotate_changes(
    snapshot_diff: SnapshotDiff,
    tool_log: Sequence[dict[str, Any]] | None,
    accounted_records: Iterable[tuple[str, str] | str] = (),
) -> list[AnnotatedChange]:
    """Label each change with tool-log attribution and whether any claim accounts for it."""
    accounted_pairs: set[tuple[str, str]] = set()
    accounted_ids: set[str] = set()
    for item in accounted_records:
        if isinstance(item, tuple):
            accounted_pairs.add(item)
        else:
            accounted_ids.add(item)

    calls_by_id: dict[str, list[dict[str, Any]]] = {}
    for entry in tool_log or ():
        if isinstance(entry, dict):
            rec_id = entry.get("record_id")
            if isinstance(rec_id, str) and rec_id:
                calls_by_id.setdefault(rec_id, []).append(deepcopy(entry))

    sent_drafts = _likely_sent_drafts(snapshot_diff)
    annotated: list[AnnotatedChange] = []
    for ch in snapshot_diff.all_changes:
        matched_calls = tuple(calls_by_id.get(ch.record_id, ()))
        attribution: AttributionLabel = (
            "no_agent_log" if tool_log is None
            else "matches_agent_call" if matched_calls
            else "no_matching_agent_call"
        )
        is_accounted = (
            (ch.collection, ch.record_id) in accounted_pairs
            or ch.record_id in accounted_ids
        )
        annotated.append(
            AnnotatedChange(
                change=ch,
                attribution=attribution,
                unclaimed=not is_accounted,
                matching_calls=matched_calls,
                likely_sent_as=(
                    sent_drafts.get(ch.record_id) if ch.change_type == "removed" else None
                ),
            )
        )
    return annotated


def find_unclaimed_changes(
    before: Snapshot,
    after: Snapshot,
    tool_log: Sequence[dict[str, Any]] | None,
    accounted_records: Iterable[tuple[str, str] | str] = (),
) -> list[AnnotatedChange]:
    """Return all changes between before and after that no claim accounts for."""
    return [
        ac
        for ac in annotate_changes(diff(before, after), tool_log, accounted_records)
        if ac.unclaimed
    ]
