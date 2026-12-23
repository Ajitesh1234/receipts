"""Read-only Composio tool client interface, fake test client, and safe config loading."""

from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

ALLOWED_GITHUB_READ_TOOLS = frozenset({"GITHUB_LIST_REPOSITORY_ISSUES"})
ALLOWED_GMAIL_READ_TOOLS = frozenset({"GMAIL_FETCH_EMAILS"})
ALLOWED_READ_TOOLS = ALLOWED_GITHUB_READ_TOOLS | ALLOWED_GMAIL_READ_TOOLS


class ReadOnlyToolError(PermissionError):
    """Raised when a tool outside the explicit read-only allowlist is requested."""


class ConfigError(RuntimeError):
    """Raised when required runtime configuration is missing or invalid."""


class ToolClient(Protocol):
    """Minimal interface for executing allowlisted read-only tools."""

    def execute_read(self, tool_slug: str, arguments: Mapping[str, Any]) -> Any:
        """Execute an allowlisted read tool and return its raw response."""


def enforce_read_only_tool(tool_slug: str) -> None:
    """Raise ReadOnlyToolError before any call if tool_slug is not allowlisted."""
    if not isinstance(tool_slug, str) or tool_slug not in ALLOWED_READ_TOOLS:
        raise ReadOnlyToolError(
            f"Refusing non-allowlisted tool {tool_slug!r}; "
            f"allowed tools: {sorted(ALLOWED_READ_TOOLS)}"
        )


def redact_secret(message: str, secret: str | None) -> str:
    """Remove any occurrence of secret from an error message."""
    if secret and secret in message:
        return message.replace(secret, "[REDACTED]")
    return message


def _read_env_keys(env_path: Path, keys: frozenset[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    if not env_path.is_file():
        return found
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k not in keys or k in found:
            continue
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in {'"', "'"}:
            v = v[1:-1]
        if v:
            found[k] = v
    return found


def load_composio_config(
    env: Mapping[str, str] | None = None,
    env_path: Path | None = None,
) -> tuple[str, str]:
    """Read COMPOSIO_API_KEY and COMPOSIO_USER_ID from env, falling back to .env."""
    source_env = os.environ if env is None else env
    api_key = source_env.get("COMPOSIO_API_KEY", "").strip()
    user_id = source_env.get("COMPOSIO_USER_ID", "").strip()

    if not api_key or not user_id:
        needed = frozenset(
            k
            for k, val in (("COMPOSIO_API_KEY", api_key), ("COMPOSIO_USER_ID", user_id))
            if not val
        )
        file_values = _read_env_keys(Path(".env") if env_path is None else env_path, needed)
        api_key = api_key or file_values.get("COMPOSIO_API_KEY", "")
        user_id = user_id or file_values.get("COMPOSIO_USER_ID", "")

    missing = [
        name
        for name, val in (("COMPOSIO_API_KEY", api_key), ("COMPOSIO_USER_ID", user_id))
        if not val
    ]
    if missing:
        raise ConfigError(
            f"Missing required configuration: {', '.join(missing)} "
            "(set in environment or .env)"
        )
    return api_key, user_id


class FakeToolClient:
    """In-memory fake ToolClient for offline tests."""

    def __init__(
        self,
        handler: Callable[[str, dict[str, Any]], Any],
    ) -> None:
        self._handler = handler
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute_read(self, tool_slug: str, arguments: Mapping[str, Any]) -> Any:
        enforce_read_only_tool(tool_slug)
        args_copy = deepcopy(dict(arguments))
        self.calls.append((tool_slug, args_copy))
        return self._handler(tool_slug, args_copy)


class ComposioToolClient:
    """Read-only Composio Python SDK client backed by composio.tools.execute()."""

    def __init__(
        self,
        api_key: str,
        user_id: str,
        *,
        version: str = "latest",
        sdk_client: Any | None = None,
    ) -> None:
        if not api_key:
            raise ConfigError("COMPOSIO_API_KEY must be non-empty")
        if not user_id:
            raise ConfigError("COMPOSIO_USER_ID must be non-empty")
        self._api_key = api_key
        self._user_id = user_id
        self._version = version
        self._resolved_versions: dict[str, str] = {}
        if sdk_client is not None:
            self._sdk = sdk_client
        else:
            try:
                from composio import Composio  # type: ignore[import-not-found]
            except ImportError as exc:
                raise RuntimeError(
                    "Composio SDK is not installed. Install with: pip install -e .[live]"
                ) from exc
            try:
                self._sdk = Composio(api_key=api_key)
            except Exception as exc:
                raise RuntimeError(
                    f"Failed to initialize Composio client: {redact_secret(str(exc), api_key)}"
                ) from None

    @classmethod
    def from_env(
        cls,
        *,
        env: Mapping[str, str] | None = None,
        env_path: Path | None = None,
        version: str = "latest",
    ) -> ComposioToolClient:
        api_key, user_id = load_composio_config(env=env, env_path=env_path)
        return cls(api_key=api_key, user_id=user_id, version=version)

    def _resolve_version(self, tool_slug: str) -> str:
        """Turn "latest" into a concrete version; the SDK refuses to execute "latest"."""
        if self._version != "latest":
            return self._version
        if tool_slug not in self._resolved_versions:
            found = self._sdk.tools.get_raw_composio_tool_by_slug(tool_slug).version
            if not isinstance(found, str) or not found or found == "latest":
                raise RuntimeError(f"No concrete version reported for {tool_slug}")
            self._resolved_versions[tool_slug] = found
        return self._resolved_versions[tool_slug]

    def execute_read(self, tool_slug: str, arguments: Mapping[str, Any]) -> Any:
        enforce_read_only_tool(tool_slug)
        try:
            version = self._resolve_version(tool_slug)
            result = self._sdk.tools.execute(
                slug=tool_slug,
                arguments=dict(arguments),
                user_id=self._user_id,
                version=version,
            )
        except Exception as exc:
            raise RuntimeError(
                f"Composio tool call failed: {redact_secret(str(exc), self._api_key)}"
            ) from None
        if hasattr(result, "model_dump"):
            result = result.model_dump()
        if isinstance(result, dict) and isinstance(result.get("error"), str):
            result = {**result, "error": redact_secret(result["error"], self._api_key)}
        return result
