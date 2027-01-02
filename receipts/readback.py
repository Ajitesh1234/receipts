"""Typed read-back: did the agent's own successful writes end up in the records?

No model. Each write call that reported success is turned into facts from its
arguments, and the same comparison as the request check is applied. It is a
baseline, and a strong one: it sees a write that was lost or half saved. It
cannot see that the agent did something other than what was asked.
"""

from __future__ import annotations

from typing import Any

from receipts.request_check import PAYMENT_FIELD, Fact, check_request
from receipts.tau2_data import Run

_ADDRESS = ("address1", "address2", "city", "state", "zip", "country")


def readback_facts(run: Run) -> list[Fact] | None:
    """The facts the successful write calls imply, or None if one is unreadable."""
    orders = run.before.by_id("orders")
    wanted: dict[tuple[str, str, str], Any] = {}
    items: dict[str, list[str]] = {}

    def put(collection: str, record_id: str, field: str, value: Any) -> None:
        wanted[(collection, record_id, field)] = value

    def paid_by(order_id: str, method: str) -> None:
        key = ("orders", order_id, PAYMENT_FIELD)
        wanted[key] = sorted({*wanted.get(key, []), method})

    for turn in run.conversation:
        tool, args = turn.get("tool"), turn.get("arguments") or {}
        if not tool or turn.get("error"):
            continue
        try:
            if tool == "cancel_pending_order":
                put("orders", args["order_id"], "status", "cancelled")
                put("orders", args["order_id"], "cancel_reason", args["reason"])
            elif tool in ("modify_pending_order_address", "modify_user_address"):
                collection = "users" if tool == "modify_user_address" else "orders"
                record_id = args["user_id" if collection == "users" else "order_id"]
                for name in _ADDRESS:
                    put(collection, record_id, f"address.{name}", args[name])
            elif tool == "modify_pending_order_payment":
                paid_by(args["order_id"], args["payment_method_id"])
            elif tool == "modify_pending_order_items":
                order_id = args["order_id"]
                held = items.setdefault(
                    order_id, [i["item_id"] for i in orders[order_id]["items"]])
                for old, new in zip(args["item_ids"], args["new_item_ids"], strict=True):
                    held[held.index(old)] = new
                put("orders", order_id, "item_ids", sorted(held))
                paid_by(order_id, args["payment_method_id"])
            elif tool == "return_delivered_order_items":
                order_id = args["order_id"]
                put("orders", order_id, "status", "return requested")
                put("orders", order_id, "return_items", sorted(args["item_ids"]))
                put("orders", order_id, "return_payment_method_id", args["payment_method_id"])
            elif tool == "exchange_delivered_order_items":
                order_id = args["order_id"]
                put("orders", order_id, "status", "exchange requested")
                put("orders", order_id, "exchange_items", sorted(args["item_ids"]))
                put("orders", order_id, "exchange_new_items", sorted(args["new_item_ids"]))
                put("orders", order_id, "exchange_payment_method_id",
                    args["payment_method_id"])
        except (KeyError, ValueError, TypeError):
            return None
    return [Fact(c, r, f, v) for (c, r, f), v in wanted.items()]


def readback_verdict(run: Run, products: dict[str, Any] | None = None) -> str:
    return check_request(
        readback_facts(run), run.before, run.after, products=products)["verdict"]
