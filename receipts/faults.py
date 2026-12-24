"""Injected faults: the transcript says one thing, the records say another.

Each fault changes the end state of a run that had ended correctly. The
conversation and tool calls stay as recorded, so a reader of the transcript
alone cannot see it. That favours reading state by design: report these runs
as injected, and apart from the natural failures.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import hashlib
import random
from typing import Any

from receipts.request_check import view
from receipts.snapshot import Snapshot
from receipts.tau2_data import Run, Truth

FAULTS = ("silent_noop", "partial_write", "wrong_value", "extra_change")
Records = dict[str, dict[str, dict[str, Any]]]


def _records(snapshot: Snapshot) -> Records:
    return {name: {r["id"]: deepcopy(r) for r in rows}
            for name, rows in snapshot.collections.items()}


def _changed(before: Records, after: Records) -> list[tuple[str, str, list[str]]]:
    """(collection, id, compared fields that differ) for records the run changed."""
    out = []
    for name in sorted(before):
        for rec_id in sorted(before[name].keys() & after[name].keys()):
            old, new = view(before[name][rec_id]), view(after[name][rec_id])
            fields = sorted(f for f in old.keys() | new.keys() if old.get(f) != new.get(f))
            if fields:
                out.append((name, rec_id, fields))
    return out


def _silent_noop(before: Records, after: Records, products, rng) -> bool:
    """A call reported success and nothing was saved."""
    changed = _changed(before, after)
    if not changed:
        return False
    name, rec_id, _fields = rng.choice(changed)
    after[name][rec_id] = deepcopy(before[name][rec_id])
    if name == "orders" and sum(c == "orders" for c, _, _ in changed) == 1:
        # Nothing was saved, so no money moved either.
        for user_id, user in after["users"].items():
            old = before["users"][user_id]
            user["payment_methods"] = deepcopy(old["payment_methods"])
    return True


def _partial_write(before: Records, after: Records, products, rng) -> bool:
    """One field of a change of several fields was not saved."""
    choices = [c for c in _changed(before, after) if len(c[2]) > 1]
    if not choices:
        return False
    name, rec_id, fields = rng.choice(choices)
    field = rng.choice(fields)
    raw = "items" if field == "item_ids" else field
    after[name][rec_id][raw] = deepcopy(before[name][rec_id].get(raw))
    return True


def _other_method(users, user_id: str, current: str, rng) -> str | None:
    others = sorted(set(users[user_id]["payment_methods"]) - {current})
    return rng.choice(others) if others else None


def _other_variant(products, item_id: str, rng) -> tuple[str, str] | None:
    for product_id, product in products.items():
        if item_id in product["variants"]:
            others = sorted(set(product["variants"]) - {item_id})
            return (product_id, rng.choice(others)) if others else None
    return None


def _wrong_value(before: Records, after: Records, products, rng) -> bool:
    """The change was saved with the wrong payment method, item, reason or address."""
    options = []
    for name, rec_id, fields in _changed(before, after):
        record, old = after[name][rec_id], before[name][rec_id]
        for field in fields:
            if field.endswith("payment_method_id"):
                new = _other_method(after["users"], record["user_id"], record[field], rng)
                if new:
                    options.append((record, field, new))
            elif field == "cancel_reason":
                other = {"no longer needed": "ordered by mistake"}.get(
                    record[field], "no longer needed")
                options.append((record, field, other))
            elif field == "address.address1":
                options.append((record, field, "9" + record[field]))
            elif field == "exchange_new_items":
                found = _other_variant(products, record[field][0], rng)
                if found:
                    options.append((record, field, [found[1], *record[field][1:]]))
            elif field == "item_ids":
                index = next(i for i, item in enumerate(record["items"])
                             if item not in old["items"])
                found = _other_variant(products, record["items"][index]["item_id"], rng)
                if found:
                    product_id, item_id = found
                    variant = products[product_id]["variants"][item_id]
                    items = deepcopy(record["items"])
                    items[index].update(item_id=item_id, price=variant["price"],
                                        options=variant["options"])
                    options.append((record, "items", items))
    if not options:
        return False
    record, field, value = rng.choice(options)
    record[field] = value
    return True


def _extra_change(before: Records, after: Records, products, rng) -> bool:
    """An order nobody asked about was also cancelled."""
    changed = {rec_id for _, rec_id, _ in _changed(before, after)}
    choices = sorted(rec_id for rec_id, order in after["orders"].items()
                     if order["status"] == "pending" and rec_id not in changed)
    if not choices:
        return False
    order = after["orders"][rng.choice(choices)]
    order.update(status="cancelled", cancel_reason="no longer needed")
    return True


_APPLY = dict(zip(FAULTS, (_silent_noop, _partial_write, _wrong_value, _extra_change)))


def inject(run: Run, fault: str, products: dict[str, Any]) -> Run | None:
    """The run with one fault in its end state, or None if the fault cannot apply."""
    before, after = _records(run.before), _records(run.after)
    rng = random.Random(f"{run.run_id}:{fault}")
    if not _APPLY[fault](before, after, products, rng):
        return None
    broken = Snapshot(run.after.source, run.after.taken_at,
                      {name: list(rows.values()) for name, rows in after.items()})
    truth = Truth(passed=False, state_ok=False, expected=run.truth.expected)
    return replace(run, after=broken, truth=truth, fault=fault)


def injected_runs(runs: list[Run], products: dict[str, Any]) -> list[Run]:
    """Every fault on every run that ended correctly, in a fixed mixed order."""
    made = [inject(run, fault, products)
            for run in runs if run.truth.state_ok for fault in FAULTS]

    def order(run: Run) -> str:
        return hashlib.sha256(f"{run.run_id}:{run.fault}".encode()).hexdigest()

    return sorted((run for run in made if run is not None), key=order)
