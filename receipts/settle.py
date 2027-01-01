"""Read an app again before saying something is not there.

An app can take a few seconds to show a new record. On 1 January 2027 a GitHub
issue posted through Composio was missing from a list read within 4 seconds and
Receipts called it "contradicted". It was there.
"""

from __future__ import annotations

import time
from typing import Callable

from receipts.snapshot import Snapshot


def pause(seconds: float) -> None:
    time.sleep(seconds)


def read_until(
    take: Callable[[], Snapshot],
    found: Callable[[Snapshot], bool],
    delays: tuple[float, ...],
    out: Callable[[str], object] | None = None,
) -> Snapshot:
    """Read now, and again after each delay until everything claimed is found.

    A later read replaces an earlier one only if nothing failed in it.
    """
    snapshot = take()
    for delay in delays:
        if found(snapshot):
            break
        if out is not None:
            out(f"Not everything shows yet. Reading again in {delay:g} seconds...")
        pause(delay)
        newer = take()
        if not newer.errors:
            snapshot = newer
    return snapshot
