"""Every model reply, saved once, with what it cost.

The same model, settings and messages are never paid for twice, a stopped
benchmark carries on where it was, and a saved file replays with no key.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from receipts.model_client import Messages, ModelClient, ModelCutOff, ModelReply

# US dollars per million tokens: Nemotron 3.5 Super VL on Token Factory,
# December 2026. The console bill is the authority.
PRICE_IN = 0.30
PRICE_OUT = 0.90


class BudgetReached(RuntimeError):
    """The next call could pass the spending cap, so it was not made."""


class NotRecorded(RuntimeError):
    """Replaying only, and this call was never made."""


def cost_usd(prompt_tokens: float, completion_tokens: float) -> float:
    return (prompt_tokens * PRICE_IN + completion_tokens * PRICE_OUT) / 1_000_000


def rough_tokens(messages: Messages) -> int:
    """High on purpose: used to stay under the cap before a call is made."""
    return sum(len(m["content"]) for m in messages) // 3 + 50


def call_key(model: str, settings: dict[str, Any], messages: Messages) -> str:
    text = json.dumps([model, settings, messages], sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


class CallStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.entries: dict[str, dict[str, Any]] = {}
        self.spent = 0.0
        if not path.is_file():
            return
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
                key, cost = entry["key"], float(entry["cost_usd"])
            except (ValueError, KeyError, TypeError):
                continue    # a line cut off when the program was stopped
            self.entries[key] = entry
            self.spent += cost

    def add(self, entry: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(entry) + "\n"
        if self.path.is_file() and not self.path.read_bytes().endswith(b"\n"):
            text = "\n" + text
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(text)
        self.entries[entry["key"]] = entry
        self.spent += entry["cost_usd"]


class StoredModelClient:
    """Answer from the store, or ask the model if the cap allows it."""

    def __init__(
        self,
        store: CallStore,
        model: str,
        settings: dict[str, Any],
        inner: ModelClient | None = None,
        max_usd: float = 0.0,
    ) -> None:
        self.store = store
        self.model = model
        self.settings = settings
        self._inner = inner
        self.max_usd = max_usd
        self.last_cost = 0.0

    def complete(self, messages: Messages) -> ModelReply:
        key = call_key(self.model, self.settings, messages)
        entry = self.store.entries.get(key)
        if entry is None:
            entry = self._ask(key, messages)
        self.last_cost = entry["cost_usd"]
        if entry["content"] is None:
            raise ModelCutOff(entry["error"], entry["prompt_tokens"],
                              entry["completion_tokens"])
        return ModelReply(entry["content"], entry["model"],
                          entry["prompt_tokens"], entry["completion_tokens"])

    def _ask(self, key: str, messages: Messages) -> dict[str, Any]:
        if self._inner is None:
            raise NotRecorded("No saved reply for this call")
        max_tokens = self.settings.get("max_tokens", 0)
        worst = cost_usd(rough_tokens(messages), max_tokens)
        if self.store.spent + worst > self.max_usd:
            raise BudgetReached(
                f"Spent ${self.store.spent:.2f} of the ${self.max_usd:.2f} cap")
        error = None
        try:
            reply = self._inner.complete(messages)
            content, model = reply.content, reply.model
            tokens = (reply.prompt_tokens, reply.completion_tokens)
        except ModelCutOff as exc:
            # Paid for, so saved: asking again would only pay again.
            content, model, error = None, self.model, str(exc)
            tokens = (exc.prompt_tokens, exc.completion_tokens)
        prompt = rough_tokens(messages) if tokens[0] is None else tokens[0]
        completion = max_tokens if tokens[1] is None else tokens[1]
        entry = {
            "key": key,
            "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "model": model, "requested_model": self.model, "settings": self.settings,
            "content": content, "error": error,
            "prompt_tokens": prompt, "completion_tokens": completion,
            "cost_usd": cost_usd(prompt, completion),
        }
        self.store.add(entry)
        return entry
