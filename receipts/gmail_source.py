"""Read-only GmailSnapshotSource for Sent and Draft mail.

Only header fields are kept; message bodies are never stored.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses
from typing import Any, Callable

from receipts.composio_client import ReadOnlyToolError, ToolClient
from receipts.snapshot import Snapshot

FETCH_TOOL = "GMAIL_FETCH_EMAILS"
FOLDER_LABELS = (("SENT", "sent"), ("DRAFT", "draft"))
DEFAULT_PAGE_SIZE = 50
DEFAULT_MAX_PAGES = 20
_EMPTY_PAGE_KEYS = frozenset({"nextPageToken", "resultSizeEstimate"})


class GmailFetchError(RuntimeError):
    """Raised internally when mail cannot be read completely and unambiguously."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _page(raw: Any) -> tuple[list[dict[str, Any]], str | None]:
    if not isinstance(raw, dict):
        raise GmailFetchError(f"Unexpected tool response type: {type(raw).__name__}")
    if raw.get("successful", True) is not True or raw.get("error") not in (None, ""):
        raise GmailFetchError(f"Tool execution failed: {raw.get('error') or 'unknown error'}")
    data = raw.get("data")
    if not isinstance(data, dict):
        raise GmailFetchError(f"Unexpected response data type: {type(data).__name__}")

    token = data.get("nextPageToken") or None
    messages = data.get("messages")
    if messages is None:
        # An empty result may omit "messages"; anything else is an unknown shape.
        empty = set(data) <= _EMPTY_PAGE_KEYS | {"messages"}
        if not empty or token or data.get("resultSizeEstimate") not in (None, 0):
            raise GmailFetchError(f"Unexpected response data shape (keys={sorted(data)})")
        messages = []
    if not isinstance(messages, list) or not all(isinstance(m, dict) for m in messages):
        raise GmailFetchError("Response 'messages' is not a list of objects")
    return messages, token


def _message_id(item: dict[str, Any]) -> str:
    msg_id = item.get("messageId") or item.get("id")
    if not isinstance(msg_id, str) or not msg_id:
        raise GmailFetchError(f"Message missing id (keys={sorted(item)})")
    return msg_id


def _header_values(item: dict[str, Any]) -> dict[str, list[str]]:
    payload = item.get("payload")
    headers = payload.get("headers") if isinstance(payload, dict) else None
    if not isinstance(headers, list) or not headers:
        raise GmailFetchError(f"Message has no payload.headers (keys={sorted(item)})")
    found: dict[str, list[str]] = {}
    for header in headers:
        if not isinstance(header, dict):
            raise GmailFetchError("Malformed header entry")
        name, value = header.get("name"), header.get("value")
        if not isinstance(name, str) or not isinstance(value, str):
            raise GmailFetchError("Malformed header entry")
        found.setdefault(name.lower(), []).append(value.replace("\r", "").replace("\n", ""))
    return found


def _addresses(values: list[str]) -> list[str]:
    """Turn 'Name <a@x>' header values into bare addresses."""
    result: list[str] = []
    for value in values:
        parsed = [addr for _, addr in getaddresses([value]) if addr]
        if "@" in value and not any("@" in addr for addr in parsed):
            raise GmailFetchError("Could not parse a recipient header")
        result.extend(parsed)
    return result


def _decode(value: str) -> str:
    try:
        return str(make_header(decode_header(value)))
    except (LookupError, UnicodeError, ValueError):
        raise GmailFetchError("Could not decode a subject header") from None


def _normalize(item: dict[str, Any], queried_label: str) -> dict[str, Any]:
    labels = item.get("labelIds")
    if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        raise GmailFetchError(f"Message missing labelIds (keys={sorted(item)})")
    if queried_label not in labels:
        raise GmailFetchError(f"Tool returned a message without the {queried_label} label")
    headers = _header_values(item)
    return {
        "id": _message_id(item),
        "folder": "draft" if "DRAFT" in labels else "sent",
        "to": _addresses(headers.get("to", [])),
        "cc": _addresses(headers.get("cc", [])),
        "subject": _decode("".join(headers.get("subject", [])[:1])),
        "labels": sorted(labels),
    }


class GmailSnapshotSource:
    """SnapshotSource that reads Sent and Draft mail for the connected account."""

    def __init__(
        self,
        client: ToolClient,
        *,
        page_size: int = DEFAULT_PAGE_SIZE,
        max_pages: int = DEFAULT_MAX_PAGES,
        clock: Callable[[], str] = _utc_now_iso,
    ) -> None:
        self.client = client
        self.page_size = page_size
        self.max_pages = max_pages
        self._clock = clock
        self.last_error: str | None = None

    def _all_pages(self, label: str, *, ids_only: bool) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        token: str | None = None
        seen_tokens: set[str] = set()
        for _ in range(self.max_pages):
            arguments: dict[str, Any] = {
                "label_ids": [label],
                "max_results": self.page_size,
                "ids_only": ids_only,
                "include_payload": not ids_only,
                "verbose": not ids_only,
            }
            if token:
                arguments["page_token"] = token
            page, token = _page(self.client.execute_read(FETCH_TOOL, arguments))
            items.extend(page)
            if token is None:
                return items
            if token in seen_tokens:
                raise GmailFetchError("Pagination repeated a page token")
            seen_tokens.add(token)
        raise GmailFetchError(f"Pagination limit reached ({self.max_pages} pages)")

    def _fetch_all(self) -> list[dict[str, Any]]:
        records: dict[str, dict[str, Any]] = {}
        for label, _folder in FOLDER_LABELS:
            # The detail fetch can silently skip messages that fail to load. An old
            # message skipped in "before" would look new later, so list ids first
            # and require every one of them in the detail result.
            listed = {_message_id(m) for m in self._all_pages(label, ids_only=True)}
            fetched: set[str] = set()
            for item in self._all_pages(label, ids_only=False):
                record = _normalize(item, label)
                fetched.add(record["id"])
                if records.setdefault(record["id"], record) != record:
                    raise GmailFetchError("A message changed while it was being read")
            missing = listed - fetched
            if missing:
                raise GmailFetchError(
                    f"{len(missing)} {label} message(s) listed but not returned"
                )
        return list(records.values())

    def take_snapshot(self) -> Snapshot:
        """Collect a Snapshot containing 'emails', or omit 'emails' on failure."""
        self.last_error = None
        try:
            emails = self._fetch_all()
        except ReadOnlyToolError:
            raise
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            self.last_error = reason
            return Snapshot(
                source="gmail", taken_at=self._clock(), errors={"emails": reason}
            )
        return Snapshot(
            source="gmail", taken_at=self._clock(), collections={"emails": emails}
        )
