"""Does a changed order line agree with the shop's own product list?

No model. tau2-bench's `modify_pending_order_items` gives every swapped item the
price and options of the last one when several change at once (reported as
issue #317 in sierra-research/tau2-bench). The ids are right, so comparing ids,
or replaying the same tool to get the answer, does not show it.
"""

from __future__ import annotations

from typing import Any

from receipts.snapshot import Snapshot


def wrong_lines(
    before: Snapshot, after: Snapshot, products: dict[str, Any]
) -> list[dict[str, Any]]:
    """Swapped-in items whose stored price or options differ from the list.

    Only items new to the order are compared: an older line may keep the price
    paid on the day. An item the list does not hold cannot be judged.
    """
    listed = {item_id: variant for product in products.values()
              for item_id, variant in product["variants"].items()}
    old = before.by_id("orders") if before.has_collection("orders") else {}
    new = after.by_id("orders") if after.has_collection("orders") else {}
    found = []
    for order_id in sorted(old.keys() & new.keys()):
        had = {line["item_id"] for line in old[order_id].get("items", [])}
        for line in new[order_id].get("items", []):
            variant = listed.get(line["item_id"])
            if line["item_id"] in had or variant is None:
                continue
            for field in ("price", "options"):
                if line.get(field) != variant[field]:
                    found.append({"collection": "orders", "id": order_id,
                                  "item_id": line["item_id"], "field": field,
                                  "found": line.get(field), "listed": variant[field]})
    return found
