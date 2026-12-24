"""Strict parsing of one JSON object from a model reply."""

from __future__ import annotations

import json
import re
from typing import Any

MAX_REPLY_CHARS = 20_000

_THINKING = re.compile(r"\A\s*<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"\A```(?:json)?\s*(.*?)\s*```\Z", re.DOTALL)


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def parse_object(text: str) -> dict[str, Any]:
    """Return the single JSON object in text, or raise ValueError.

    A leading think block and one code fence are removed. Nothing else is
    repaired: prose around the object makes the reply unusable.
    """
    if len(text) > MAX_REPLY_CHARS:
        raise ValueError("reply is too long")
    body = _THINKING.sub("", text).strip()
    fenced = _FENCE.match(body)
    if fenced:
        body = fenced.group(1)
    try:
        value = json.loads(body, object_pairs_hook=_no_duplicate_keys)
    except RecursionError:
        raise ValueError("reply is nested too deeply") from None
    if not isinstance(value, dict):
        raise ValueError("reply is not a JSON object")
    return value
