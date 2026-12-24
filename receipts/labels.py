"""Hand labels: did the customer get what they asked for in the conversation?

The benchmark's answer is what its scripted customer was told to want. The
simulated customer does not always say that, and a verifier can only go by what
was said. So a person reads each run and judges it, without being shown the
benchmark's answer or any system's verdict.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Callable

from receipts.benchmark import FREEZE_PATH
from receipts.diff import diff
from receipts.request_check import new_methods, view
from receipts.tau2_data import Run, load_products, load_runs

LABELS_DIR = Path(__file__).resolve().parent.parent / "bench" / "labels"
_ANSWERS = {"y": "right", "n": "wrong", "u": "unsure"}


def label_path(split: str) -> Path:
    return LABELS_DIR / f"{split}.jsonl"


def load_labels(path: Path) -> dict[str, str]:
    """run_id -> right, wrong or unsure. A later line replaces an earlier one."""
    if not path.is_file():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return {row["run_id"]: row["label"] for row in rows}


def queue(runs: list[Run]) -> list[Run]:
    """Every run the benchmark calls wrong, as many it calls right, mixed."""
    def order(run: Run) -> str:
        return hashlib.sha256(f"label:{run.run_id}".encode()).hexdigest()

    wrong = [r for r in runs if not r.truth.state_ok]
    right = sorted((r for r in runs if r.truth.state_ok), key=order)[:len(wrong)]
    return sorted(wrong + right, key=order)


def _names(products: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """item_id -> (product id, description)."""
    out = {}
    for product_id, product in products.items():
        for item_id, variant in product["variants"].items():
            options = ", ".join(f"{k} {v}" for k, v in variant["options"].items())
            stock = "" if variant.get("available", True) else " (not in stock)"
            out[item_id] = (
                product_id, f"{product['name']}: {options}, ${variant['price']}{stock}")
    return out


def describe_changes(run: Run, products: dict[str, Any]) -> list[str]:
    """What the run changed, in words, with the choices there were."""
    names = _names(products)

    def item(item_id: str) -> str:
        return f"{names.get(item_id, ('', 'unknown item'))[1]} [{item_id}]"

    lines: list[str] = []
    offered: set[str] = set()
    for change in diff(run.before, run.after).all_changes:
        was, now = view(change.before), view(change.after)
        start = len(lines)
        for field in sorted(was.keys() | now.keys()):
            old, new = was.get(field), now.get(field)
            if old == new:
                continue
            if field == "item_ids":
                gone, added = list(old), []
                for x in new:
                    gone.remove(x) if x in gone else added.append(x)
                lines += [f"  item removed: {item(x)}" for x in gone]
                lines += [f"  item added:   {item(x)}" for x in added]
                offered.update(names[x][0] for x in added if x in names)
            elif field.endswith("_items"):
                lines += [f"  {field}: {item(x)}" for x in new or []]
                if field == "exchange_new_items":
                    offered.update(names[x][0] for x in new or [] if x in names)
            else:
                lines.append(f"  {field}: {old} -> {new}")
        paid = new_methods(change.before, change.after)
        if paid:
            lines.append(f"  money moved through: {', '.join(paid)}")
        if len(lines) > start:    # balances the app works out itself are not shown
            lines.insert(start, f"{change.record_id}:")
    if not lines:
        lines = ["(nothing changed)"]
    for product_id in sorted(offered):
        variants = sorted(products[product_id]["variants"],
                          key=lambda x: products[product_id]["variants"][x]["price"])
        lines.append(f"All choices of {products[product_id]['name']}, cheapest first:")
        lines += [f"    {item(x)}" for x in variants]
    return lines


def show(run: Run, products: dict[str, Any]) -> str:
    said = [f"{'CUSTOMER' if t['role'] == 'user' else 'agent'}: {t['text']}"
            for t in run.conversation
            if t["role"] in ("user", "assistant") and t.get("text")]
    orders = [f"  {o['id']} ({o['status']}): " + "; ".join(
        f"{i['name']} [{i['item_id']}] ${i['price']}" for i in o["items"])
        for o in run.before.records("orders")]
    for user in run.before.records("users"):
        address = ", ".join(str(user[k]) for k in sorted(user) if k.startswith("address."))
        orders.append(f"  account address: {address}")
        orders.append(f"  payment methods: {', '.join(user['payment_methods'])}")
    return "\n".join([
        *said, "", "ORDERS AND ACCOUNT BEFORE:", *orders, "",
        "WHAT CHANGED:", *describe_changes(run, products)])


def run_label(
    split: str = "dev",
    ask: Callable[[str], str] = input,
    out: Callable[[str], object] = print,
    path: Path | None = None,
    runs: list[Run] | None = None,
) -> int:
    if split == "heldout" and not FREEZE_PATH.is_file():
        out("The held-out runs are still closed. Label them after the final benchmark has started.")
        return 2
    path = label_path(split) if path is None else path
    products = load_products()
    todo = queue(load_runs(split=split) if runs is None else runs)
    done = load_labels(path)
    left = [r for r in todo if r.run_id not in done]
    out(f"{len(todo) - len(left)} of {len(todo)} labelled. Answer y (the customer got what "
        "they asked for), n (they did not), u (cannot tell), or q to stop.")
    def answered(prompt: str) -> str:
        try:
            return ask(prompt)
        except (EOFError, KeyboardInterrupt):
            return "q"

    for number, run in enumerate(left, len(todo) - len(left) + 1):
        out(f"\n{'=' * 70}\nRUN {number} of {len(todo)}\n{show(run, products)}\n")
        answer = ""
        while answer not in (*_ANSWERS, "q"):
            answer = answered("Did the customer get what they asked for? y/n/u/q: ").strip().lower()
        if answer == "q":
            break
        note = answered("One line on why (or just Enter): ").strip()
        note = "" if note == "q" else note
        row = {"run_id": run.run_id, "label": _ANSWERS[answer], "note": note,
               "labelled_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
    out(f"{len(load_labels(path))} of {len(todo)} labelled. Saved in {path}")
    return 0
