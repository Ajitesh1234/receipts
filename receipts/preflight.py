"""`python -m receipts preflight`: check the model works before spending on a benchmark.

Costs about one or two cents. It never prints a key.
"""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Callable

from receipts.call_store import cost_usd
from receipts.composio_client import ConfigError, _read_env_keys
from receipts.compiler import CompileError
from receipts.model_client import (
    ModelError, TokenFactoryClient, list_models, load_model_settings, load_nebius_config,
)
from receipts.model_json import parse_object
from receipts.request_check import check_request
from receipts.request_compiler import compile_request
from receipts.tau2_data import load_products, load_runs

# Model calls in one full dev benchmark: three systems on 200 runs, one on 624.
_DEV_CALLS = 1224


def _one_request(client: Any, run: Any, products: dict[str, Any], out: Callable) -> bool:
    started = time.monotonic()
    try:
        request = compile_request(run.conversation, run.before, products, client)
    except (ModelError, CompileError) as exc:
        out(f"  FAILED: {exc}")
        return False
    seconds = time.monotonic() - started
    reply = request.reply
    cost = cost_usd(reply.prompt_tokens or 0, reply.completion_tokens or 0)
    verdict = check_request(request.facts, run.before, run.after, request.unclear)["verdict"]
    out(f"  ok: {len(request.facts)} facts, verdict {verdict}, {seconds:.0f}s, "
        f"{reply.prompt_tokens} tokens in, {reply.completion_tokens} out, ${cost:.4f}")
    out(f"  at this size a full dev benchmark is about ${cost * _DEV_CALLS:.2f}")
    return True


def preflight(
    out: Callable[[str], object] = print,
    models: Callable[[str], list[str]] = list_models,
    make_client: Callable[..., Any] = TokenFactoryClient,
    env_path: Path | None = None,
    env: dict[str, str] | None = None,
) -> int:
    try:
        key, model = load_nebius_config(env, env_path)
        settings = load_model_settings(env, env_path)
    except ConfigError as exc:
        out(f"1. settings: FAILED: {exc}")
        return 2
    out(f"1. settings: key found, model {model}, {settings or 'default settings'}")

    try:
        available = models(key)
    except ModelError as exc:
        out(f"2. model list: FAILED: {exc}")
        return 2
    if model not in available:
        close = [m for m in available if "nemotron" in m.lower()]
        out(f"2. model list: FAILED: {model} is not offered to this key.")
        out("   Nemotron models offered: " + (", ".join(close) or "none"))
        return 2
    out("2. model list: ok")

    try:
        client = make_client(key, model, **settings)
        reply = client.complete([
            {"role": "system", "content": 'Reply with the JSON object {"ok": true}.'},
            {"role": "user", "content": "Reply now."}])
        parse_object(reply.content)
    except (ConfigError, ModelError, ValueError) as exc:
        out(f"3. small call: FAILED: {exc}")
        return 2
    out("3. small call: ok, JSON came back")

    run, products = load_runs()[0], load_products()
    out("4. one real request with your settings:")
    good = _one_request(client, run, products, out)
    if settings.get("reasoning") != "none":
        out("5. the same request with reasoning off (cheaper; accuracy must be measured):")
        quick = make_client(key, model, **{**settings, "reasoning": "none"})
        _one_request(quick, run, products, out)

    path = Path(".env") if env_path is None else env_path
    others = _read_env_keys(path, frozenset({"TAVILY_API_KEY", "COMPOSIO_API_KEY"}))
    for name in ("TAVILY_API_KEY", "COMPOSIO_API_KEY"):
        out(f"{name}: {'found' if name in others else 'not in .env'}")
    return 0 if good else 1
