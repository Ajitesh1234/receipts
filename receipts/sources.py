"""SnapshotSource interface and in-memory implementation."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from receipts.snapshot import Snapshot


class SnapshotSource(Protocol):
    """Interface for code-only application state snapshot collectors."""

    def take_snapshot(self) -> Snapshot:
        """Collect and return a point-in-time Snapshot."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class InMemorySnapshotSource:
    """In-memory SnapshotSource for local testing and Milestone 1 demos."""

    def __init__(
        self,
        source: str = "in_memory",
        *,
        emails: list[dict[str, Any]] | None = None,
        issues: list[dict[str, Any]] | None = None,
        clock: Callable[[], str] = _utc_now_iso,
    ) -> None:
        self.source = source
        self._clock = clock
        self._emails: list[dict[str, Any]] = deepcopy(emails) if emails else []
        self._issues: list[dict[str, Any]] = deepcopy(issues) if issues else []

    def add_email(self, record: dict[str, Any]) -> None:
        self._emails.append(deepcopy(record))

    def update_email(self, record_id: str, **updates: Any) -> None:
        for rec in self._emails:
            if rec.get("id") == record_id:
                rec.update(deepcopy(updates))
                return
        raise KeyError(f"Email {record_id!r} not found")

    def add_issue(self, record: dict[str, Any]) -> None:
        self._issues.append(deepcopy(record))

    def update_issue(self, record_id: str, **updates: Any) -> None:
        for rec in self._issues:
            if rec.get("id") == record_id:
                rec.update(deepcopy(updates))
                return
        raise KeyError(f"Issue {record_id!r} not found")

    def take_snapshot(self) -> Snapshot:
        return Snapshot(
            source=self.source,
            taken_at=self._clock(),
            collections={
                "emails": deepcopy(self._emails),
                "issues": deepcopy(self._issues),
            },
        )
