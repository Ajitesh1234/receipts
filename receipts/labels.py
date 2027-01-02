"""Hand labels for the runs the benchmark calls wrong.

The benchmark's answer is what its scripted customer was told to want. The
simulated customer does not always say that, and a verifier can only go by what
was said. So for each such run a person is shown the two outcomes, what
happened and what the script expected, as A and B without saying which is
which, and picks the one the customer asked for. A person must do this: an AI
answer is not a hand label.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Callable

from receipts.benchmark import FREEZE_PATH
from receipts.request_check import new_methods, view
from receipts.tau2_data import Run, load_products, load_runs

LABELS_DIR = Path(__file__).resolve().parent.parent / "bench" / "labels"
_METHOD = "compare"
_PROMPT = "Which did the customer ask for? a / b / n=neither / u=cannot tell / m=more / q=stop: "


def label_path(split: str, who: str | None = None) -> Path:
    """The author's answers are in <split>.jsonl, anyone else's in <split>_<name>.jsonl."""
    return LABELS_DIR / (f"{split}.jsonl" if who is None else f"{split}_{who}.jsonl")


def valid_name(who: str) -> bool:
    return re.fullmatch(r"[a-z0-9-]{1,30}", who) is not None


def load_labels(path: Path) -> dict[str, str]:
    """run_id -> right, wrong or unsure. A later line replaces an earlier one."""
    labels: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if row["method"] == _METHOD:
                    labels[row["run_id"]] = row["label"]
            except (ValueError, KeyError, TypeError):
                continue
    return labels


def _order(run_id: str) -> str:
    return hashlib.sha256(f"label:{run_id}".encode()).hexdigest()


def queue(runs: list[Run]) -> list[Run]:
    """The runs the benchmark calls wrong, in a fixed mixed order."""
    return sorted((r for r in runs if not r.truth.state_ok), key=lambda r: _order(r.run_id))


def _item_names(products: dict[str, Any]) -> dict[str, str]:
    out = {}
    for product in products.values():
        for item_id, variant in product["variants"].items():
            options = ", ".join(f"{k} {v}" for k, v in variant["options"].items())
            out[item_id] = f"{product['name']} ({options}) ${variant['price']}"
    return out


def differences(run: Run, products: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Where the two outcomes differ: (what happened, what the script expected)."""
    names = _item_names(products)

    def listed(ids: list[str]) -> str:
        return "; ".join(f"{names.get(i, 'item')} [{i}]" for i in ids) or "nothing"

    happened: list[str] = []
    expected: list[str] = []
    for collection, label in (("orders", "order"), ("users", "account")):
        before = run.before.by_id(collection)
        end = run.after.by_id(collection)
        wanted = run.truth.expected.by_id(collection)
        for record_id in sorted(end.keys() | wanted.keys()):
            old = before.get(record_id, {})
            a, b = end.get(record_id, old), wanted.get(record_id, old)
            start, va, vb = view(old), view(a), view(b)
            head = f"{label} {record_id}"
            address = sorted(k for k in va.keys() | vb.keys() if k.startswith("address."))

            def add(name: str, one: str, two: str, initial: str) -> None:
                if one != two:
                    for lines, value in ((happened, one), (expected, two)):
                        same = "  (same as before)" if value == initial else ""
                        lines.append(f"{head} {name}: {value}{same}")

            def place(record: dict[str, Any]) -> str:
                return ", ".join(str(record.get(k)) for k in address if record.get(k))

            add("address", place(va), place(vb), place(start))
            for field in sorted((va.keys() | vb.keys()) - set(address)):
                x, y, z = va.get(field), vb.get(field), start.get(field)
                if x == y:
                    continue
                if field == "item_ids":
                    only_a, only_b = list(x or []), []
                    for item_id in y or []:
                        only_a.remove(item_id) if item_id in only_a else only_b.append(item_id)
                    held = set(z or [])
                    for lines, only in ((happened, only_a), (expected, only_b)):
                        kept = "  (kept as it was)" if only and set(only) <= held else ""
                        lines.append(f"{head} contains: {listed(only)}{kept}")
                elif field.endswith("_items"):
                    add(field.replace("_", " "), listed(x or []), listed(y or []),
                        listed(z or []))
                else:
                    add(field.replace("_", " "), str(x or "none"), str(y or "none"),
                        str(z or "none"))
            paid_a, paid_b = new_methods(old, a), new_methods(old, b)
            add("money goes through", ", ".join(paid_a) or "no money moved",
                ", ".join(paid_b) or "no money moved", "no money moved")
    return happened, expected


def happened_is_a(run_id: str) -> bool:
    return int(_order(run_id)[-1], 16) % 2 == 0


def show(run: Run, products: dict[str, Any], full: bool = False) -> str:
    happened, expected = differences(run, products)
    a, b = (happened, expected) if happened_is_a(run.run_id) else (expected, happened)
    said = [f"{'CUSTOMER' if t['role'] == 'user' else 'agent'}: {t['text']}"
            for t in run.conversation
            if t["role"] in (("user", "assistant") if full else ("user",)) and t.get("text")]
    return "\n".join([
        *said, "",
        "  A:", *(f"    {line}" for line in a), "",
        "  B:", *(f"    {line}" for line in b)])


def record(path: Path, run_id: str, answer: str) -> None:
    """Save one answer: a, b, n (neither) or u (cannot tell)."""
    if answer in ("a", "b"):
        choice = "happened" if (answer == "a") == happened_is_a(run_id) else "benchmark"
    else:
        choice = "neither" if answer == "n" else "unsure"
    label = {"happened": "right", "benchmark": "wrong",
             "neither": "wrong", "unsure": "unsure"}[choice]
    row = {"run_id": run_id, "label": label, "choice": choice, "method": _METHOD,
           "labelled_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")


def import_answers(
    text: str, split: str, who: str,
    out: Callable[[str], object] = print,
    path: Path | None = None,
    runs: list[Run] | None = None,
) -> int:
    """Save the answer letters a second person got from docs/label.html."""
    if split == "heldout" and not FREEZE_PATH.is_file():
        out("The held-out runs are still closed.")
        return 2
    todo = queue(load_runs(split=split) if runs is None else runs)
    letters = "".join(text.split()).lower()
    if len(letters) != len(todo) or set(letters) - set("abnu-"):
        out(f"Need {len(todo)} letters of a, b, n, u or - (skipped). Got {len(letters)}.")
        return 2
    path = label_path(split, who) if path is None else path
    for run, answer in zip(todo, letters):
        if answer != "-":
            record(path, run.run_id, answer)
    out(f"{len(load_labels(path))} of {len(todo)} saved in {path}")
    return 0


def agreement(first: dict[str, str], other: dict[str, str]) -> dict[str, Any]:
    """How far two people agree, on the runs both could decide."""
    both = [(first[k], other[k]) for k in sorted(first.keys() & other.keys())
            if first[k] != "unsure" and other[k] != "unsure"]
    if not both:
        return {"decided_by_both": 0, "same": 0, "kappa": None}
    n = len(both)
    same = sum(a == b for a, b in both)
    chance = sum((sum(a == v for a, _ in both) / n) * (sum(b == v for _, b in both) / n)
                 for v in ("right", "wrong"))
    kappa = None if chance == 1 else (same / n - chance) / (1 - chance)
    return {"decided_by_both": n, "same": same, "kappa": kappa}


def run_agreement(split: str = "dev", out: Callable[[str], object] = print,
                  folder: Path | None = None) -> int:
    folder = LABELS_DIR if folder is None else folder
    first = load_labels(folder / f"{split}.jsonl")
    others = sorted(folder.glob(f"{split}_*.jsonl"))
    if not first or not others:
        out("Needs your own labels and at least one other person's.")
        return 2
    for path in others:
        other = load_labels(path)
        result = agreement(first, other)
        kappa = "n/a" if result["kappa"] is None else f"{result['kappa']:.2f}"
        out(f"{path.stem.removeprefix(split + '_')}: same answer on {result['same']} of "
            f"{result['decided_by_both']} runs you both decided, Cohen's kappa {kappa}. "
            f"They found {sum(v == 'right' for v in other.values())} right, "
            f"{sum(v == 'wrong' for v in other.values())} wrong, "
            f"{sum(v == 'unsure' for v in other.values())} unsure.")
    return 0


def run_label(
    split: str = "dev",
    ask: Callable[[str], str] = input,
    out: Callable[[str], object] = print,
    path: Path | None = None,
    runs: list[Run] | None = None,
    redo: set[str] | None = None,
) -> int:
    """`redo` asks again for every run of those tasks; the new answer replaces the old."""
    if split == "heldout" and not FREEZE_PATH.is_file():
        out("The held-out runs are still closed. Label them after the final benchmark has started.")
        return 2
    path = label_path(split) if path is None else path
    products = load_products()
    todo = queue(load_runs(split=split) if runs is None else runs)
    done = load_labels(path)
    if redo is not None:
        unknown = sorted(redo - {str(r.task_id) for r in todo})
        if unknown:
            out(f"No such task among these runs: {', '.join(unknown)}")
            return 2
        todo = [r for r in todo if str(r.task_id) in redo]
        done = {}
    left = [r for r in todo if r.run_id not in done]
    out(f"{len(todo) - len(left)} of {len(todo)} done. Only the customer's messages are shown; "
        "type m if a \"yes\" needs the question before it. Do not ask an AI.")

    def answered() -> str:
        try:
            return ask(_PROMPT).strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "q"

    for number, run in enumerate(left, len(todo) - len(left) + 1):
        out(f"\n{'=' * 70}\nRUN {number} of {len(todo)}\n{show(run, products)}\n")
        answer = answered()
        while answer not in ("a", "b", "n", "u", "q"):
            if answer == "m":
                out(show(run, products, full=True))
            answer = answered()
        if answer == "q":
            break
        record(path, run.run_id, answer)
    saved = load_labels(path)
    out(f"{sum(r.run_id in saved for r in todo)} of {len(todo)} done. Saved in {path}")
    return 0
