"""Turn a tau2-bench retail result file into before/after records per run.

Run this inside an environment that has tau2 installed. Receipts itself does
not need tau2: it reads the file written here. See bench/README.md.

    TAU2_DATA_DIR=<tau2 repo>/data python bench/tau2_export.py RESULTS.json OUT.jsonl.gz
"""

import gzip
import json
from pathlib import Path
import sys

from loguru import logger
from tau2.data_model.simulation import Results
from tau2.domains.retail.environment import get_environment

COLLECTIONS = ("orders", "users")
FLATTEN = ("address", "name")


def database(env):
    return env.tools.db.model_dump(mode="json")


def record(rec_id, row):
    """One record in Receipts form: nested address and name become dotted keys."""
    out = {"id": rec_id}
    for key, value in row.items():
        if key in FLATTEN and isinstance(value, dict):
            out.update({f"{key}.{part}": inner for part, inner in value.items()})
        else:
            out[key] = value
    return out


def build(task, history, strict):
    env = get_environment()
    state = task.initial_state
    env.set_state(
        state.initialization_data if state else None,
        state.initialization_actions if state else None,
        list(history),
        strict=strict,
    )
    return env


def scope_of(messages, base):
    """Users the conversation mentions, and their orders. Never uses the answer."""
    text = json.dumps([m.model_dump(mode="json") for m in messages])
    users = {uid for uid in base["users"] if uid in text}
    users |= {o["user_id"] for oid, o in base["orders"].items() if oid in text}
    orders = {oid for oid, o in base["orders"].items() if o["user_id"] in users}
    return {"users": users, "orders": orders}


def changed_ids(base, other):
    return {
        name: {k for k in set(base[name]) | set(other[name])
               if base[name].get(k) != other[name].get(k)}
        for name in ("products", *COLLECTIONS)
    }


def conversation(messages):
    # A reader of the transcript needs to know which calls failed.
    errors = {m.id: m.content for m in messages if m.role == "tool" and m.error}
    turns = []
    for message in messages:
        if message.role not in ("user", "assistant"):
            continue
        if message.content:
            turns.append({"role": message.role, "text": message.content})
        for call in getattr(message, "tool_calls", None) or []:
            turn = {"role": message.role, "tool": call.name, "arguments": call.arguments}
            if call.id in errors:
                turn["error"] = str(errors[call.id])[:300]
            turns.append(turn)
    return turns


def tool_log(messages, env):
    log = []
    for message in messages:
        for call in getattr(message, "tool_calls", None) or []:
            if env._has_tool(call.name) and env._is_mutating_tool(call.name):
                target = call.arguments.get("order_id") or call.arguments.get("user_id")
                log.append({"tool": call.name, "record_id": target})
    return log


def export(results_path, out_path):
    logger.remove()
    results = Results.load(results_path)
    tasks = {task.id: task for task in results.tasks}
    base = database(get_environment())
    probe = get_environment()
    lines, drift = [], 0

    for sim in results.simulations:
        task = tasks[sim.task_id]
        history = (task.initial_state.message_history if task.initial_state else None) or []
        try:
            done = build(task, sim.messages, True)
        except ValueError:
            drift += 1
            done = build(task, sim.messages, False)
        gold = build(task, history, False)
        for action in task.evaluation_criteria.actions or []:
            try:
                gold.make_tool_call(
                    tool_name=action.name, requestor=action.requestor, **action.arguments
                )
            except Exception:
                pass  # tau2 skips golden actions that fail, and so must we

        state_ok = done.get_db_hash() == gold.get_db_hash()
        recorded = sim.reward_info.db_check
        if recorded is None or recorded.db_match != state_ok:
            raise SystemExit(f"replay disagrees with the recorded result: run {sim.id}")

        after, want = database(done), database(gold)
        did, should = changed_ids(base, after), changed_ids(base, want)
        if did["products"] or should["products"]:
            raise SystemExit(f"a product changed, which is not exported: run {sim.id}")
        scope = scope_of(sim.messages, base)
        for name in COLLECTIONS:
            if not should[name] <= scope[name] | did[name]:
                raise SystemExit(f"expected change outside the conversation: run {sim.id}")
            scope[name] |= did[name]

        def rows(source, ids):
            return [record(k, source[name][k]) for k in sorted(ids) if k in source[name]]

        before_rows, after_rows, expected = {}, {}, {}
        for name in COLLECTIONS:
            before_rows[name] = rows(base, scope[name])
            after_rows[name] = rows(after, scope[name])
            expected[name] = rows(want, should[name])

        lines.append(json.dumps({
            "run_id": sim.id,
            "task_id": sim.task_id,
            "trial": sim.trial,
            "conversation": conversation(sim.messages),
            "tool_log": tool_log(sim.messages, probe),
            "before": before_rows,
            "after": after_rows,
            "truth": {
                "passed": sim.reward_info.reward == 1,
                "state_ok": state_ok,
                "expected": expected,
            },
        }, sort_keys=True))

    catalogue = {
        pid: {"name": product["name"], "variants": {
            vid: {k: v[k] for k in ("options", "price", "available")}
            for vid, v in product["variants"].items()}}
        for pid, product in base["products"].items()
    }
    products = Path(out_path).with_name("tau2_retail_products.json")
    products.write_text(json.dumps(catalogue, sort_keys=True) + "\n", encoding="utf-8")

    with open(out_path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as packed:
        packed.write(("\n".join(lines) + "\n").encode("utf-8"))
    print(f"wrote {len(lines)} runs to {out_path} (strict replay drift: {drift})")


if __name__ == "__main__":
    export(sys.argv[1], sys.argv[2])
