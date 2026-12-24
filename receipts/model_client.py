"""Nebius Token Factory chat client, plus fake, recording and replay clients."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol
import urllib.error
import urllib.request

from receipts.composio_client import ConfigError, _read_env_keys, redact_secret

# Fixed on purpose: hosted inference goes to Token Factory only, and the API
# key is never sent anywhere else.
CHAT_URL = "https://api.tokenfactory.nebius.com/v1/chat/completions"

Messages = list[dict[str, str]]


class ModelError(RuntimeError):
    """The model could not be reached or did not return a usable reply."""


@dataclass(frozen=True)
class ModelReply:
    content: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ModelClient(Protocol):
    def complete(self, messages: Messages) -> ModelReply:
        """Return the model's reply to a list of chat messages."""


def load_nebius_config(
    env: Mapping[str, str] | None = None, env_path: Path | None = None
) -> tuple[str, str]:
    """Read NEBIUS_API_KEY and NEBIUS_MODEL from the environment, then .env."""
    source = os.environ if env is None else env
    names = ("NEBIUS_API_KEY", "NEBIUS_MODEL")
    values = {name: source.get(name, "").strip() for name in names}
    needed = frozenset(name for name, value in values.items() if not value)
    if needed:
        found = _read_env_keys(Path(".env") if env_path is None else env_path, needed)
        values.update(found)
    missing = [name for name in names if not values[name]]
    if missing:
        raise ConfigError(
            f"Missing required configuration: {', '.join(missing)} (set in environment or .env)"
        )
    return values["NEBIUS_API_KEY"], values["NEBIUS_MODEL"]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would forward the Authorization header to the new address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _http_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=timeout) as response:
        return response.read()


class TokenFactoryClient:
    """Minimal chat-completions client using only the standard library."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        max_tokens: int = 4000,
        timeout: float = 120.0,
        post: Callable[[str, dict[str, str], bytes, float], bytes] = _http_post,
    ) -> None:
        if not api_key or not model:
            raise ConfigError("API key and model ID must be non-empty")
        self._api_key = api_key
        self.model = model
        self._max_tokens = max_tokens
        self._timeout = timeout
        self._post = post

    @classmethod
    def from_env(cls, **kwargs: Any) -> TokenFactoryClient:
        api_key, model = load_nebius_config()
        return cls(api_key, model, **kwargs)

    def complete(self, messages: Messages) -> ModelReply:
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": 0,
                "max_tokens": self._max_tokens,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            raw = self._post(CHAT_URL, headers, body, self._timeout)
            data = json.loads(raw)
            choice = data["choices"][0]
            content = choice["message"]["content"]
            usage = data.get("usage") or {}
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                detail = ""
            raise ModelError(
                redact_secret(f"HTTP {exc.code} from Token Factory: {detail}", self._api_key)
            ) from None
        except Exception as exc:
            raise ModelError(
                redact_secret(f"Token Factory request failed: {exc!r}", self._api_key)
            ) from None

        if choice.get("finish_reason") == "length":
            raise ModelError("Reply was cut off at max_tokens")
        if not isinstance(content, str) or not content.strip():
            raise ModelError("Reply had no content")
        return ModelReply(
            content=content,
            model=str(data.get("model") or self.model),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )


class FakeModelClient:
    """Offline stand-in: a function of the messages returns the reply text."""

    def __init__(self, handler: Callable[[Messages], str]) -> None:
        self._handler = handler
        self.calls: list[Messages] = []

    def complete(self, messages: Messages) -> ModelReply:
        self.calls.append([dict(m) for m in messages])
        return ModelReply(content=self._handler(messages), model="fake")


class RecordingModelClient:
    """Append every reply to a JSONL file so it can be replayed without credits."""

    def __init__(self, inner: ModelClient, path: Path) -> None:
        self._inner = inner
        self._path = path

    def complete(self, messages: Messages) -> ModelReply:
        reply = self._inner.complete(messages)
        line = {
            "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "messages": messages,
            "content": reply.content,
            "model": reply.model,
            "prompt_tokens": reply.prompt_tokens,
            "completion_tokens": reply.completion_tokens,
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
        return reply


class ReplayModelClient:
    """Answer from a recording. Unknown messages are an error, never a guess."""

    def __init__(self, path: Path) -> None:
        self._replies: dict[str, ModelReply] = {}
        for text in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(text)
            self._replies[json.dumps(row["messages"], sort_keys=True)] = ModelReply(
                content=row["content"],
                model=row["model"],
                prompt_tokens=row.get("prompt_tokens"),
                completion_tokens=row.get("completion_tokens"),
            )

    def complete(self, messages: Messages) -> ModelReply:
        reply = self._replies.get(json.dumps(messages, sort_keys=True))
        if reply is None:
            raise ModelError("No recorded reply for these messages")
        return reply
