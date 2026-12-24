"""Nebius Token Factory chat client, plus fake, recording and replay clients."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any, Callable, Mapping, Protocol
import urllib.error
import urllib.request

from receipts.composio_client import ConfigError, _read_env_keys, redact_secret

# Fixed on purpose: hosted inference goes to Token Factory only, and the API
# key is never sent anywhere else.
CHAT_URL = "https://api.tokenfactory.nebius.com/v1/chat/completions"
MODELS_URL = "https://api.tokenfactory.nebius.com/v1/models"
# Optional settings; both change what the model returns.
REASONING = ("none", "low", "medium", "high")
DEFAULT_MAX_TOKENS = 8000
_RETRY_CODES = frozenset({429, 500, 502, 503, 504})

Messages = list[dict[str, str]]


class ModelError(RuntimeError):
    """The model could not be reached or did not return a usable reply."""


class ModelCutOff(ModelError):
    """The model answered, and was paid for, but gave nothing usable."""

    def __init__(self, message: str, prompt_tokens: int | None = None,
                 completion_tokens: int | None = None) -> None:
        super().__init__(message)
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens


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


def load_model_settings(
    env: Mapping[str, str] | None = None, env_path: Path | None = None
) -> dict[str, Any]:
    """NEBIUS_REASONING and NEBIUS_MAX_TOKENS, when set."""
    source = os.environ if env is None else env
    names = ("NEBIUS_REASONING", "NEBIUS_MAX_TOKENS")
    values = {name: source.get(name, "").strip() for name in names}
    needed = frozenset(name for name, value in values.items() if not value)
    values.update(_read_env_keys(Path(".env") if env_path is None else env_path, needed))
    settings: dict[str, Any] = {}
    if values.get("NEBIUS_REASONING"):
        settings["reasoning"] = values["NEBIUS_REASONING"].lower()
    if values.get("NEBIUS_MAX_TOKENS"):
        try:
            settings["max_tokens"] = int(values["NEBIUS_MAX_TOKENS"])
        except ValueError:
            raise ConfigError("NEBIUS_MAX_TOKENS must be a number") from None
    return settings


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would forward the Authorization header to the new address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _send(request: urllib.request.Request, timeout: float) -> bytes:
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(request, timeout=timeout) as response:
        return response.read()


def _http_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
    return _send(urllib.request.Request(url, data=body, headers=headers, method="POST"), timeout)


def _http_get(url: str, headers: dict[str, str], timeout: float) -> bytes:
    return _send(urllib.request.Request(url, headers=headers, method="GET"), timeout)


def list_models(
    api_key: str, *, get: Callable[[str, dict[str, str], float], bytes] = _http_get
) -> list[str]:
    """Model IDs this key can call."""
    try:
        raw = get(MODELS_URL, {"Authorization": f"Bearer {api_key}"}, 60.0)
        return sorted(str(row["id"]) for row in json.loads(raw)["data"])
    except urllib.error.HTTPError as exc:
        raise ModelError(_http_message(exc, api_key)) from None
    except Exception as exc:
        raise ModelError(
            redact_secret(f"Could not list models: {exc!r}", api_key)) from None


def _http_message(exc: urllib.error.HTTPError, api_key: str) -> str:
    try:
        detail = exc.read().decode("utf-8", "replace")[:300]
    except Exception:
        detail = ""
    return redact_secret(f"HTTP {exc.code} from Token Factory: {detail}", api_key)


class TokenFactoryClient:
    """Minimal chat-completions client using only the standard library."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        timeout: float = 180.0,
        reasoning: str | None = None,
        post: Callable[[str, dict[str, str], bytes, float], bytes] = _http_post,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not api_key or not model:
            raise ConfigError("API key and model ID must be non-empty")
        if reasoning is not None and reasoning not in REASONING:
            raise ConfigError(f"NEBIUS_REASONING must be one of {', '.join(REASONING)}")
        self._reasoning = reasoning
        self._sleep = sleep
        self._api_key = api_key
        self.model = model
        self._max_tokens = max_tokens
        self._timeout = timeout
        self._post = post

    @classmethod
    def from_env(cls, **kwargs: Any) -> TokenFactoryClient:
        api_key, model = load_nebius_config()
        for name, value in load_model_settings().items():
            kwargs.setdefault(name, value)
        return cls(api_key, model, **kwargs)

    @property
    def settings(self) -> dict[str, Any]:
        """Everything besides the messages that changes a reply."""
        return {"max_tokens": self._max_tokens, "reasoning": self._reasoning}

    def complete(self, messages: Messages) -> ModelReply:
        request: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": self._max_tokens,
            "response_format": {"type": "json_object"},
        }
        if self._reasoning is not None:
            request["reasoning_effort"] = self._reasoning
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        raw = self._post_with_retries(headers, json.dumps(request).encode("utf-8"))
        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            content = choice["message"]["content"]
            usage = data.get("usage") or {}
        except Exception as exc:
            raise ModelError(
                redact_secret(f"Unreadable reply from Token Factory: {exc!r}", self._api_key)
            ) from None

        tokens = (usage.get("prompt_tokens"), usage.get("completion_tokens"))
        if choice.get("finish_reason") == "length":
            raise ModelCutOff("Reply was cut off at max_tokens", *tokens)
        if not isinstance(content, str) or not content.strip():
            raise ModelCutOff("Reply had no content", *tokens)
        return ModelReply(
            content=content,
            model=str(data.get("model") or self.model),
            prompt_tokens=tokens[0],
            completion_tokens=tokens[1],
        )

    def _post_with_retries(self, headers: dict[str, str], body: bytes) -> bytes:
        """Wait and retry when the service is busy or the network drops."""
        for wait in (2.0, 8.0, None):
            try:
                return self._post(CHAT_URL, headers, body, self._timeout)
            except urllib.error.HTTPError as exc:
                if exc.code not in _RETRY_CODES or wait is None:
                    raise ModelError(_http_message(exc, self._api_key)) from None
            except Exception as exc:
                if not isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)) \
                        or wait is None:
                    raise ModelError(redact_secret(
                        f"Token Factory request failed: {exc!r}", self._api_key)) from None
            self._sleep(wait)
        raise ModelError("Token Factory request failed")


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
