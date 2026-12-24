"""Snapshot data model and schema validation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any

# Collections the live sources read. Others exist only in benchmark data.
LIVE_COLLECTIONS = frozenset({"emails", "issues"})
EMAIL_FOLDERS = frozenset({"draft", "sent", "inbox"})

COLLECTION_FIELDS: dict[str, frozenset[str]] = {
    "emails": frozenset({"id", "folder", "to", "cc", "subject", "labels"}),
    "issues": frozenset({"id", "repo", "title", "state", "labels"}),
    # tau2 retail. Nested address and name are flattened to dotted keys.
    "orders": frozenset({
        "id", "order_id", "user_id", "items", "status", "fulfillments",
        "payment_history", "cancel_reason", "exchange_items", "exchange_new_items",
        "exchange_payment_method_id", "exchange_price_difference", "return_items",
        "return_payment_method_id", "address.address1", "address.address2",
        "address.city", "address.country", "address.state", "address.zip",
    }),
    "users": frozenset({
        "id", "user_id", "email", "payment_methods", "orders", "name.first_name",
        "name.last_name", "address.address1", "address.address2", "address.city",
        "address.country", "address.state", "address.zip",
    }),
}

_EMAIL_LIST_FIELDS = frozenset({"to", "cc", "labels"})
_ISSUE_LIST_FIELDS = frozenset({"labels"})


def _validate_str_list(value: Any, field_name: str, record_id: str) -> None:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise ValueError(
            f"Record {record_id!r}: field {field_name!r} must be a list of strings"
        )


def _validate_record(collection: str, record: Any, seen_ids: set[str]) -> None:
    if not isinstance(record, dict):
        raise ValueError(f"Collection {collection!r} records must be dicts")

    allowed = COLLECTION_FIELDS[collection]
    unknown = set(record.keys()) - allowed
    if unknown:
        raise ValueError(
            f"Collection {collection!r} has unknown fields: {sorted(unknown)}"
        )

    record_id = record.get("id")
    if not isinstance(record_id, str) or not record_id:
        raise ValueError(f"Collection {collection!r} record missing non-empty string 'id'")
    if record_id in seen_ids:
        raise ValueError(f"Collection {collection!r} has duplicate id {record_id!r}")
    seen_ids.add(record_id)

    if collection == "emails":
        folder = record.get("folder")
        if folder is not None and folder not in EMAIL_FOLDERS:
            raise ValueError(f"Email {record_id!r}: invalid folder {folder!r}")
        for lf in _EMAIL_LIST_FIELDS:
            if lf in record:
                _validate_str_list(record[lf], lf, record_id)
        if "subject" in record and not isinstance(record["subject"], str):
            raise ValueError(f"Email {record_id!r}: 'subject' must be a string")

    elif collection == "issues":
        for sf in ("repo", "title", "state"):
            if sf in record and not isinstance(record[sf], str):
                raise ValueError(f"Issue {record_id!r}: {sf!r} must be a string")
        for lf in _ISSUE_LIST_FIELDS:
            if lf in record:
                _validate_str_list(record[lf], lf, record_id)


@dataclass(frozen=True)
class Snapshot:
    """Point-in-time snapshot of application collections."""

    source: str
    taken_at: str
    collections: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source:
            raise ValueError("Snapshot 'source' must be a non-empty string")
        if not isinstance(self.taken_at, str) or not self.taken_at:
            raise ValueError("Snapshot 'taken_at' must be a non-empty string")
        if not isinstance(self.collections, dict):
            raise ValueError("Snapshot 'collections' must be a dict")
        if not isinstance(self.errors, dict):
            raise ValueError("Snapshot 'errors' must be a dict")

        normalized: dict[str, list[dict[str, Any]]] = {}
        for col, records in self.collections.items():
            if col not in COLLECTION_FIELDS:
                raise ValueError(f"Unknown collection: {col!r}")
            if not isinstance(records, list):
                raise ValueError(f"Collection {col!r} must be a list of records")
            seen_ids: set[str] = set()
            copied_records: list[dict[str, Any]] = []
            for rec in records:
                _validate_record(col, rec, seen_ids)
                copied_records.append(deepcopy(rec))
            normalized[col] = copied_records

        normalized_errors: dict[str, str] = {}
        for col, msg in self.errors.items():
            if col not in COLLECTION_FIELDS:
                raise ValueError(f"Unknown collection in errors: {col!r}")
            if not isinstance(msg, str) or not msg:
                raise ValueError(f"Error reason for collection {col!r} must be a non-empty string")
            normalized_errors[col] = msg

        object.__setattr__(self, "collections", normalized)
        object.__setattr__(self, "errors", normalized_errors)

    def has_collection(self, collection: str) -> bool:
        """Return True if the snapshot explicitly includes the given collection."""
        return collection in self.collections

    def records(self, collection: str) -> list[dict[str, Any]]:
        """Return records in the given collection."""
        if collection not in COLLECTION_FIELDS:
            raise ValueError(f"Unknown collection: {collection!r}")
        if collection not in self.collections:
            raise KeyError(f"Collection {collection!r} missing from snapshot")
        return self.collections[collection]

    def by_id(self, collection: str) -> dict[str, dict[str, Any]]:
        """Return a mapping of record id -> record for the given collection."""
        return {rec["id"]: rec for rec in self.records(collection)}

    def to_dict(self) -> dict[str, Any]:
        """Serialize snapshot to a plain dict."""
        data: dict[str, Any] = {
            "source": self.source,
            "taken_at": self.taken_at,
        }
        for col in sorted(self.collections):
            data[col] = deepcopy(self.collections[col])
        if self.errors:
            data["errors"] = dict(sorted(self.errors.items()))
        return data

    def canonical_hash(self) -> str:
        """SHA-256 of what was observed; capture time is excluded."""
        data = self.to_dict()
        del data["taken_at"]
        payload = json.dumps(data, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Snapshot:
        """Construct a Snapshot from a dict with source, taken_at, and collections."""
        if not isinstance(data, dict):
            raise ValueError("Snapshot data must be a dict")
        source = data.get("source")
        taken_at = data.get("taken_at")
        errors = data.get("errors", {})
        collections = {
            k: v for k, v in data.items() if k not in {"source", "taken_at", "errors"}
        }
        return cls(source=source, taken_at=taken_at, collections=collections, errors=errors)
