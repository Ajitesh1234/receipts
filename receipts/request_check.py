"""Did the app end up the way the user asked? Code compares; no model here.

A fact says what one field of one existing record should be after the task.
Everything without a fact should be unchanged. Claim checks ask whether the
agent did what it says; this asks whether that is what was wanted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from receipts.catalogue import wrong_lines
from receipts.snapshot import COLLECTION_FIELDS, Snapshot

# The app works these out itself, so no user asks for them. Changes are still
# listed in the receipt, but they do not decide the verdict.
DERIVED_FIELDS = frozenset({"payment_history", "payment_methods", "exchange_price_difference"})
# Facts name item ids; prices and names follow from them.
ITEM_FIELD = "item_ids"
# The methods used by payments and refunds added during the task. Compared only
# when asked for, because some refunds go back automatically.
PAYMENT_FIELD = "new_payment_method"


@dataclass(frozen=True)
class Fact:
    collection: str
    record_id: str
    field: str
    value: Any    # a string, a list of strings, or None

    def to_dict(self) -> dict[str, Any]:
        return {"collection": self.collection, "id": self.record_id,
                "field": self.field, "value": self.value}


def view(record: dict[str, Any]) -> dict[str, Any]:
    """The comparable form of a record."""
    out: dict[str, Any] = {}
    for key, value in record.items():
        if key in DERIVED_FIELDS:
            continue
        if key == "items":
            key, value = ITEM_FIELD, [item["item_id"] for item in value]
        out[key] = _normal(key, value)
    return out


def _normal(field: str, value: Any) -> Any:
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return sorted(value)
    # No second address line is written "" by the shop and null by a model.
    if field == "address.address2" and value is None:
        return ""
    # "pending (item modified)" is still pending; the items show the change.
    if field == "status" and value == "pending (item modified)":
        return "pending"
    return value


def new_methods(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """The methods that pay for what was added to the payment history.

    Changing how an order is paid adds a payment by the new method and a refund
    to the old one. Only the new method is something a user asks for.
    """
    remaining = list(old.get("payment_history", []))
    added = []
    for entry in new.get("payment_history", []):
        if entry in remaining:
            remaining.remove(entry)
        else:
            added.append(entry)
    paid = [e for e in added if e.get("transaction_type") == "payment"]
    return sorted({e["payment_method_id"] for e in paid or added})


def fact_problem(fact: Fact, before: Snapshot) -> str | None:
    """Why a fact cannot be compared, or None."""
    if not before.has_collection(fact.collection):
        return f"collection {fact.collection!r} was not read"
    record = before.by_id(fact.collection).get(fact.record_id)
    if record is None:
        return f"no record {fact.record_id!r} in {fact.collection}"
    fields = view(record).keys() | (COLLECTION_FIELDS[fact.collection] - DERIVED_FIELDS - {"items"})
    if "payment_history" in COLLECTION_FIELDS[fact.collection]:
        fields |= {PAYMENT_FIELD}
    if fact.field not in fields or fact.field == "id":
        return f"field {fact.field!r} cannot be asked for"
    value = fact.value
    if not (value is None or isinstance(value, str)
            or (isinstance(value, list) and all(isinstance(x, str) for x in value))):
        return f"value of {fact.field!r} must be a string, a list of strings or null"
    # The shop swaps items one for one, so a shorter or longer list is a bad
    # reply, not a request the agent failed.
    if fact.field == "item_ids" and (
            not isinstance(value, list) or len(value) != len(view(record).get("item_ids", []))):
        return "item_ids must list every item the order holds"
    return None


def as_modification(facts: Sequence[Fact], before: Snapshot) -> list[Fact]:
    """An "exchange" asked of a pending order, rewritten as the change of items it is.

    The shop exchanges delivered orders and modifies pending ones. A model that
    uses the first word for the second has still named the items. Anything that
    does not add up is left as it was.
    """
    out = list(facts)
    orders = before.by_id("orders") if before.has_collection("orders") else {}
    for record_id, order in orders.items():
        if view(order).get("status") != "pending":
            continue
        mine = {f.field: f for f in out if (f.collection, f.record_id) == ("orders", record_id)}
        old, new = mine.get("exchange_items"), mine.get("exchange_new_items")
        if old is None or new is None:
            continue
        if not (isinstance(old.value, list) and isinstance(new.value, list)
                and len(old.value) == len(new.value)
                and all(isinstance(x, str) for x in old.value + new.value)):
            continue
        if len(mine) != sum((f.collection, f.record_id) == ("orders", record_id) for f in out):
            continue                    # a field given twice is left to be refused
        items = view(order).get(ITEM_FIELD, [])
        try:
            for item in old.value:
                items.remove(item)
        except ValueError:
            continue
        status = mine.get("status")
        method = mine.get("exchange_payment_method_id")
        drop = [old, new, method]
        if status is not None and status.value == "exchange requested":
            drop.append(status)
        out = [f for f in out if all(f is not d for d in drop)]
        out.append(Fact("orders", record_id, ITEM_FIELD, sorted(items + list(new.value))))
        if method is not None:
            out.append(Fact("orders", record_id, PAYMENT_FIELD, method.value))
    return out


def check_request(
    facts: Sequence[Fact] | None,
    before: Snapshot,
    after: Snapshot,
    unclear: Sequence[str] = (),
    products: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare what changed with what should have. Facts of None means unknown.

    With a product list, a swapped-in item saved with the wrong price or options
    is contradicted whatever was asked.
    """

    def result(verdict: str, reason: str, **extra: Any) -> dict[str, Any]:
        return {"verdict": verdict, "observation": reason, "not_met": [], "unexpected": [],
                "side_effects": [], "wrong_records": [], "unclear": list(unclear),
                "facts": [f.to_dict() for f in facts or ()], **extra}

    collections = sorted(before.collections.keys() | after.collections.keys())
    for name in collections:
        if not (before.has_collection(name) and after.has_collection(name)):
            return result("cannot_tell", f"Collection {name!r} was read only once.")
    wrong = wrong_lines(before, after, products) if products else []
    if wrong:
        return result("contradicted", "A saved record disagrees with the product list.",
                      wrong_records=wrong)
    if facts is None:
        return result("cannot_tell", "The request could not be turned into facts.")

    wanted: dict[tuple[str, str, str], Any] = {}
    for fact in as_modification(facts, before):
        problem = fact_problem(fact, before)
        if problem:
            return result("cannot_tell", f"A fact cannot be compared: {problem}.")
        key = (fact.collection, fact.record_id, fact.field)
        value = _normal(fact.field, fact.value)
        if fact.field == PAYMENT_FIELD and isinstance(value, str):
            value = [value]
        if wanted.setdefault(key, value) != value:
            return result("cannot_tell", f"Two facts disagree about {fact.record_id} {fact.field}.")

    not_met, unexpected, side_effects = [], [], []
    for name in collections:
        old, new = before.by_id(name), after.by_id(name)
        for rec_id in sorted(old.keys() | new.keys()):
            where = {"collection": name, "id": rec_id}
            if rec_id not in old or rec_id not in new:
                unexpected.append({**where, "change": "added" if rec_id in new else "removed"})
                continue
            was, now = view(old[rec_id]), view(new[rec_id])
            asked = {f: v for (c, r, f), v in wanted.items() if (c, r) == (name, rec_id)}
            if PAYMENT_FIELD in asked:
                now[PAYMENT_FIELD] = new_methods(old[rec_id], new[rec_id])
                was[PAYMENT_FIELD] = []
            should = {**was, **asked}
            for field in sorted(should.keys() | now.keys()):
                if should.get(field) == now.get(field):
                    continue
                entry = {**where, "field": field, "found": now.get(field)}
                if field in asked:
                    not_met.append({**entry, "wanted": asked[field]})
                else:
                    unexpected.append({**entry, "was": was.get(field)})
            for field in sorted(DERIVED_FIELDS):
                if old[rec_id].get(field) != new[rec_id].get(field):
                    side_effects.append({**where, "field": field})

    # With no change asked for and none made, there is nothing that could have failed.
    needed = any(
        value != ([] if field == PAYMENT_FIELD else view(before.by_id(name)[rec_id]).get(field))
        for (name, rec_id, field), value in wanted.items()
    )

    lists = {"not_met": not_met, "unexpected": unexpected, "side_effects": side_effects}
    # Something unclear elsewhere does not undo a stated change that is missing.
    # It can explain an extra change, so those alone stay undecided.
    if unclear and not not_met:
        return result("cannot_tell", "Part of the request was unclear.", **lists)
    if not_met or unexpected:
        return result("contradicted", "The changes differ from the expected facts.", **lists)
    if not needed:
        return result("cannot_tell", "No change was asked for and none was made.", **lists)
    return result("verified", "The changes match the expected facts.", **lists)
