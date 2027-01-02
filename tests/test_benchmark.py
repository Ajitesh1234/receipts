import json
import urllib.error

import pytest

from receipts import benchmark_cli, labels
from receipts.__main__ import main
from receipts.benchmark import (
    SYSTEMS, Refused, build_systems, estimate, fingerprint, open_heldout, run_benchmark,
    select_runs,
)
from receipts.call_store import (
    BudgetReached, CallStore, NotRecorded, StoredModelClient, cost_usd,
)
from receipts.model_client import (
    FakeModelClient, ModelCutOff, ModelError, ModelReply, TokenFactoryClient, list_models,
    load_model_settings,
)
from receipts.preflight import preflight
from receipts.readback import readback_verdict
from receipts.report import against, bootstrap, markdown, rate, scores, wilson
from receipts.tau2_data import load_products

SETTINGS = {"max_tokens": 100, "reasoning": None}
MESSAGES = [{"role": "user", "content": "hello " * 100}]


def _answer(messages):
    if messages[0]["content"].startswith("You check the work"):
        return '{"verdict": "verified", "reason": "fine"}'
    return '{"facts": [], "unclear": []}'


class Counting:
    def __init__(self, handler=_answer):
        self.calls, self._handler = 0, handler

    def complete(self, messages):
        self.calls += 1
        return ModelReply(self._handler(messages), "fake", 1000, 100)


def _client(tmp_path, inner, max_usd=10.0):
    return StoredModelClient(CallStore(tmp_path / "calls.jsonl"), "m", SETTINGS, inner, max_usd)


def test_a_saved_call_is_never_paid_for_twice(tmp_path):
    inner = Counting()
    client = _client(tmp_path, inner)
    first = client.complete(MESSAGES)
    again = _client(tmp_path, inner)
    assert again.complete(MESSAGES).content == first.content
    assert inner.calls == 1
    assert again.store.spent == pytest.approx(cost_usd(1000, 100))
    other = _client(tmp_path, inner)
    other.settings = {**SETTINGS, "reasoning": "none"}
    other.complete(MESSAGES)
    assert inner.calls == 2        # different settings, different answer


def test_the_cap_stops_the_call_before_it_is_made(tmp_path):
    inner = Counting()
    client = _client(tmp_path, inner, max_usd=0.0)
    with pytest.raises(BudgetReached):
        client.complete(MESSAGES)
    assert inner.calls == 0


def test_replay_only_refuses_unknown_calls(tmp_path):
    with pytest.raises(NotRecorded):
        _client(tmp_path, None).complete(MESSAGES)


def test_a_cut_off_reply_is_charged_and_saved(tmp_path):
    def cut(messages):
        raise ModelCutOff("cut", 1000, 100)
    inner = Counting(cut)
    for _ in range(2):
        with pytest.raises(ModelCutOff):
            _client(tmp_path, inner).complete(MESSAGES)
    assert inner.calls == 1
    assert CallStore(tmp_path / "calls.jsonl").spent > 0


def test_a_half_written_line_does_not_break_the_store(tmp_path):
    client = _client(tmp_path, Counting())
    client.complete(MESSAGES)
    with client.store.path.open("a") as handle:
        handle.write('{"key": "half')
    store = CallStore(client.store.path)
    assert len(store.entries) == 1
    store.add({"key": "next", "cost_usd": 0.5})
    assert len(CallStore(client.store.path).entries) == 2


def test_missing_token_counts_are_charged_high(tmp_path):
    client = _client(tmp_path, FakeModelClient(_answer))
    client.complete(MESSAGES)
    assert client.last_cost >= cost_usd(200, 100)


def _bench(tmp_path, inner, max_usd=10.0, limit=3):
    products = load_products()
    runs = select_runs("dev", products, limit)
    client = _client(tmp_path, inner, max_usd)
    rows, stopped = run_benchmark(
        runs, build_systems(list(SYSTEMS), products, client), client, lambda line: None)
    return runs, rows, stopped


def test_injected_runs_reuse_replies_where_the_input_is_the_same(tmp_path):
    inner = Counting()
    runs, rows, stopped = _bench(tmp_path, inner)
    injected = sum(r.fault is not None for r in runs)
    assert stopped is None and injected > 0
    assert len(rows) == len(runs) * len(SYSTEMS)
    # receipts, user-only and the transcript judge: once per natural run.
    # The state judge sees the changes, so it is asked for every run.
    assert inner.calls == 3 * 3 + len(runs)


def test_a_stopped_benchmark_carries_on(tmp_path):
    first = Counting()
    _, rows, stopped = _bench(tmp_path, first, max_usd=0.004)
    assert stopped and "cap" in stopped and rows
    second = Counting()
    runs, rows, stopped = _bench(tmp_path, second, max_usd=10.0)
    assert stopped is None and len(rows) == len(runs) * len(SYSTEMS)
    assert first.calls + second.calls == 9 + len(runs)


def test_the_plan_counts_only_missing_calls(tmp_path):
    products = load_products()
    runs = select_runs("dev", products, 3)
    store = CallStore(tmp_path / "calls.jsonl")
    calls, usd = estimate(runs, list(SYSTEMS), products, store, "m", SETTINGS)
    assert calls == 9 + len(runs) and usd > 0
    _bench(tmp_path, Counting())
    store = CallStore(tmp_path / "calls.jsonl")
    assert estimate(runs, list(SYSTEMS), products, store, "m", SETTINGS) == (0, 0)


def test_three_failures_in_a_row_stop_it(tmp_path):
    def down(messages):
        raise ModelError("HTTP 503")
    inner = Counting(down)
    _, rows, stopped = _bench(tmp_path, inner)
    assert "no reply" in stopped
    assert inner.calls == 3
    assert {r["system"] for r in rows} <= {"readback"}


def test_a_run_with_a_missing_reply_is_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    calls = []

    def once_down(messages):
        calls.append(1)
        if len(calls) == 2:
            raise ModelError("HTTP 503")
        return _answer(messages)

    fake = Counting(once_down)
    fake.model, fake.settings = "m", SETTINGS
    monkeypatch.setattr(benchmark_cli.TokenFactoryClient, "from_env",
                        classmethod(lambda cls, **kw: fake))
    command = ["benchmark", "--limit", "2", "--natural-only", "--max-usd", "5"]
    assert main(command) == 1
    assert "runs scored by every system: 1 of 2" in capsys.readouterr().out
    assert main(command) == 0
    assert "runs scored by every system: 2 of 2" in capsys.readouterr().out


def test_false_alarms_are_compared_run_by_run():
    rows = [_row("receipts", "verified", True), _row("other", "contradicted", True),
            _row("receipts", "contradicted", True, task="2", run="r2"),
            _row("other", "contradicted", True, task="2", run="r2")]
    [pair] = against(rows, state_ok=True, verdict="contradicted")
    assert (pair["n"], pair["only_main"], pair["only_theirs"]) == (2, 0, 1)
    assert pair["difference"] == 0.5
    assert "False alarms against Receipts" in markdown(rows, {"split": "dev"}, None)


def test_the_hybrid_asks_the_judge_only_when_read_back_sees_nothing(tmp_path):
    products = load_products()
    runs = select_runs("dev", products, 3)
    inner = Counting()
    decide = build_systems(["readback+judge"], products,
                           _client(tmp_path, inner))["readback+judge"]
    lost = [r for r in runs if readback_verdict(r, products) == "contradicted"]
    rest = [r for r in runs if r not in lost]
    assert lost and rest
    assert {decide(r) for r in lost} == {"contradicted"} and inner.calls == 0
    assert {decide(r) for r in rest} == {"verified"} and inner.calls > 0


def test_unknown_system_is_refused():
    with pytest.raises(Refused):
        build_systems(["oracle"], {}, Counting())


def _row(system, verdict, state_ok, task="1", run="r1", fault=None):
    return {"system": system, "set": "injected" if fault else "natural", "run_id": run,
            "task_id": task, "fault": fault, "state_ok": state_ok, "verdict": verdict,
            "unusable": False, "cost_usd": 0.01}


def test_rates_count_the_right_things():
    rows = []
    for number, (state_ok, mine, theirs) in enumerate([
            (False, "contradicted", "verified"), (False, "verified", "verified"),
            (True, "verified", "contradicted"), (True, "cannot_tell", "verified")]):
        rows.append(_row("receipts", mine, state_ok, str(number), f"r{number}"))
        rows.append(_row("judge-state", theirs, state_ok, str(number), f"r{number}"))
    # Only one system judged this one, so it is left out of the comparison.
    rows.append(_row("receipts", "verified", False, "9", "r9"))
    table = scores(rows)["natural"]
    assert (table["receipts"]["caught"]["hits"], table["receipts"]["caught"]["n"]) == (1, 2)
    assert table["receipts"]["false_verified"]["hits"] == 1
    assert table["receipts"]["false_alarm"]["hits"] == 0
    assert table["judge-state"]["false_alarm"]["hits"] == 1
    assert table["receipts"]["verified_that_are_wrong"]["n"] == 2
    [pair] = against(rows)
    assert (pair["only_main"], pair["only_theirs"], pair["difference"]) == (0, 1, 0.5)
    text = markdown(rows, {"split": "dev"}, "cap reached")
    assert "Stopped early: cap reached" in text and "1/2 = 50%" in text


def test_intervals_never_claim_certainty():
    rows = [_row("receipts", "contradicted", False, str(i), f"r{i}") for i in range(10)]
    value = rate(rows, lambda r: r["verdict"] == "verified")
    assert value["low"] == 0.0 and value["high"] > 0.2
    low, high = wilson(5, 10)
    assert 0.2 < low < 0.5 < high < 0.8
    assert bootstrap([("a", 1.0), ("a", 1.0), ("b", 0.0)]) == (0.0, 1.0)


def test_heldout_is_locked_to_the_code_that_opened_it(tmp_path):
    root = tmp_path / "repo"
    (root / "receipts").mkdir(parents=True)
    (root / "receipts" / "a.py").write_bytes(b"x = 1\n")
    marker = root / "opened.json"
    open_heldout("m", SETTINGS, marker, root)
    open_heldout("m", SETTINGS, marker, root)        # resuming is fine
    before = fingerprint(root)
    (root / "receipts" / "a.py").write_bytes(b"x = 1\r\n")
    assert fingerprint(root) == before               # Windows line endings
    licence = root / "bench" / "data" / "LICENSE-tau2"
    licence.parent.mkdir(parents=True, exist_ok=True)
    licence.write_bytes(b"MIT\n")
    with_licence = fingerprint(root)
    licence.write_bytes(b"MIT\r\n")
    assert fingerprint(root) == with_licence         # also for files with no suffix
    licence.unlink()
    (root / "receipts" / "a.py").write_bytes(b"x = 2\n")
    with pytest.raises(Refused, match="fingerprint"):
        open_heldout("m", SETTINGS, marker, root)
    with pytest.raises(Refused, match="model"):
        open_heldout("other", SETTINGS, marker, root)


@pytest.mark.parametrize("extra", [
    [], ["--final", "--limit", "3"], ["--final", "--systems", "readback"],
    ["--final", "--natural-only"],
])
def test_heldout_cannot_be_peeked_at(extra, capsys):
    assert main(["benchmark", "--split", "heldout", *extra]) == 2
    assert "Could not start" in capsys.readouterr().out


def test_heldout_stays_closed_to_replay_and_labelling(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(benchmark_cli, "FREEZE_PATH", tmp_path / "none.json")
    monkeypatch.setattr(labels, "FREEZE_PATH", tmp_path / "none.json")
    assert main(["benchmark", "--split", "heldout", "--final", "--offline"]) == 2
    assert main(["label", "--split", "heldout"]) == 2
    out = capsys.readouterr().out
    assert "not been opened" in out and "still closed" in out


def test_offline_replay_rebuilds_the_report_without_a_key(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    fake = Counting()
    fake.model, fake.settings = "m", SETTINGS
    monkeypatch.setattr(benchmark_cli.TokenFactoryClient, "from_env",
                        classmethod(lambda cls, **kw: fake))
    base = ["benchmark", "--limit", "2", "--max-usd", "5"]
    assert main(base) == 0
    live = (tmp_path / "recordings" / "report-dev.json").read_text()
    paid = fake.calls
    assert main([*base, "--offline"]) == 0
    assert fake.calls == paid
    assert json.loads(live)["scores"] == json.loads(
        (tmp_path / "recordings" / "report-dev.json").read_text())["scores"]


def _reply_bytes(content='{"a": 1}', finish="stop"):
    return json.dumps({"choices": [{"message": {"content": content}, "finish_reason": finish}],
                       "usage": {"prompt_tokens": 7, "completion_tokens": 3}}).encode()


def test_reasoning_setting_is_sent_only_when_set():
    bodies = []

    def post(url, headers, body, timeout):
        bodies.append(json.loads(body))
        return _reply_bytes()

    TokenFactoryClient("k", "m", post=post).complete(MESSAGES)
    TokenFactoryClient("k", "m", post=post, reasoning="none").complete(MESSAGES)
    assert "reasoning_effort" not in bodies[0]
    assert bodies[1]["reasoning_effort"] == "none"


def test_cut_off_reply_keeps_its_token_counts():
    client = TokenFactoryClient(
        "k", "m", post=lambda *a: _reply_bytes("", "length"))
    with pytest.raises(ModelCutOff) as caught:
        client.complete(MESSAGES)
    assert (caught.value.prompt_tokens, caught.value.completion_tokens) == (7, 3)


def _http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, None)


def test_busy_service_is_retried_and_refusals_are_not():
    waits, tries = [], []

    def busy_twice(*args):
        tries.append(1)
        if len(tries) < 3:
            raise _http_error(429)
        return _reply_bytes()

    client = TokenFactoryClient("k", "m", post=busy_twice, sleep=waits.append)
    assert client.complete(MESSAGES).content == '{"a": 1}'
    assert waits == [2.0, 8.0]

    for error, expected in ((_http_error(403), 1), (urllib.error.URLError("down"), 3),
                            (ValueError("bug"), 1)):
        calls = []

        def fail(*args, error=error):
            calls.append(1)
            raise error

        with pytest.raises(ModelError):
            TokenFactoryClient("k", "m", post=fail, sleep=lambda s: None).complete(MESSAGES)
        assert len(calls) == expected


def test_settings_from_env_file(tmp_path):
    path = tmp_path / ".env"
    path.write_text("NEBIUS_REASONING=NONE\nNEBIUS_MAX_TOKENS=900\n")
    assert load_model_settings({}, path) == {"reasoning": "none", "max_tokens": 900}
    assert load_model_settings({}, tmp_path / "missing") == {}
    with pytest.raises(Exception, match="NEBIUS_REASONING"):
        TokenFactoryClient("k", "m", reasoning="maximum")


def test_model_list_and_preflight(tmp_path):
    raw = json.dumps({"data": [{"id": "nvidia/Nemotron-x"}, {"id": "other"}]}).encode()
    assert list_models("k", get=lambda *a: raw) == ["nvidia/Nemotron-x", "other"]

    env = {"NEBIUS_API_KEY": "secret-key", "NEBIUS_MODEL": "nvidia/Nemotron-x"}
    lines = []

    def make(key, model, **kwargs):
        client = Counting(lambda m: '{"facts": [], "unclear": [], "ok": true}'
                          if m[1]["content"] == "Reply now." else '{"facts": [], "unclear": []}')
        return client

    code = preflight(lines.append, lambda key: ["nvidia/Nemotron-x"], make,
                     tmp_path / "none", env)
    text = "\n".join(lines)
    assert code == 0, text
    assert "secret-key" not in text and "reasoning off" in text

    lines.clear()
    assert preflight(lines.append, lambda key: ["nvidia/Nemotron-y"], make,
                     tmp_path / "none", env) == 2
    assert "Nemotron-y" in "\n".join(lines)
