import io
import json
import urllib.error

import pytest

from receipts.composio_client import ConfigError
from receipts.model_client import (
    CHAT_URL,
    FakeModelClient,
    ModelError,
    RecordingModelClient,
    ReplayModelClient,
    TokenFactoryClient,
    load_nebius_config,
)
from receipts.model_json import parse_object

MESSAGES = [{"role": "user", "content": "hi"}]


def _reply(content='{"a": 1}', finish="stop"):
    return json.dumps(
        {
            "model": "m",
            "choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 3},
        }
    ).encode()


def test_request_goes_to_token_factory_and_usage_is_read():
    seen = {}

    def post(url, headers, body, timeout):
        seen.update(url=url, headers=headers, body=json.loads(body))
        return _reply()

    reply = TokenFactoryClient("k3y", "m", post=post).complete(MESSAGES)
    assert seen["url"] == CHAT_URL
    assert seen["headers"]["Authorization"] == "Bearer k3y"
    assert seen["body"]["model"] == "m" and seen["body"]["temperature"] == 0
    assert (reply.prompt_tokens, reply.completion_tokens) == (10, 3)


def test_http_error_never_shows_the_key():
    def post(url, headers, body, timeout):
        raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(b"bad key k3y"))

    with pytest.raises(ModelError) as caught:
        TokenFactoryClient("k3y", "m", post=post).complete(MESSAGES)
    assert "401" in str(caught.value) and "k3y" not in str(caught.value)


@pytest.mark.parametrize(
    "raw", [_reply(finish="length"), _reply(content=None), b"<html>", b"{}"]
)
def test_unusable_responses_raise(raw):
    with pytest.raises(ModelError):
        TokenFactoryClient("k", "m", post=lambda *a: raw).complete(MESSAGES)


def test_config_from_env_file_and_missing_names(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("NEBIUS_API_KEY=abc\nNEBIUS_MODEL=vendor/model\n")
    assert load_nebius_config(env={}, env_path=env_file) == ("abc", "vendor/model")
    with pytest.raises(ConfigError, match="NEBIUS_API_KEY, NEBIUS_MODEL"):
        load_nebius_config(env={}, env_path=tmp_path / "absent")


def test_recorded_reply_replays_and_unknown_messages_raise(tmp_path):
    path = tmp_path / "r" / "log.jsonl"
    RecordingModelClient(FakeModelClient(lambda m: "yes"), path).complete(MESSAGES)
    replay = ReplayModelClient(path)
    assert replay.complete(MESSAGES).content == "yes"
    with pytest.raises(ModelError):
        replay.complete([{"role": "user", "content": "other"}])


def test_json_parsing_is_strict():
    assert parse_object('<think>x {</think>\n```json\n{"a": 1}\n```') == {"a": 1}
    for bad in ('Sure: {"a": 1}', "[1]", '{"a": 1, "a": 2}', "[" * 5000 + "]" * 5000):
        with pytest.raises(ValueError):
            parse_object(bad)
