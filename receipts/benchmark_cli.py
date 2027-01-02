"""`python -m receipts benchmark`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from receipts.benchmark import (
    DEFAULT_MODEL, FREEZE_PATH, SYSTEMS, Refused, build_systems, estimate, fingerprint,
    open_heldout, run_benchmark, select_runs,
)
from receipts.call_store import CallStore, StoredModelClient
from receipts.catalogue import wrong_lines
from receipts.composio_client import ConfigError
from receipts.judge import PROMPT_VERSION as JUDGE_PROMPT
from receipts.labels import label_path, load_labels
from receipts.model_client import TokenFactoryClient
from receipts.report import markdown, paired, scores
from receipts.request_compiler import PROMPT_VERSION as REQUEST_PROMPT
from receipts.tau2_data import load_products


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--final", action="store_true", help="Required to open held-out runs")
    parser.add_argument("--limit", type=int, help="Only this many natural runs (and their faults)")
    parser.add_argument("--natural-only", action="store_true", help="Skip injected faults")
    parser.add_argument("--disputed", action="store_true",
                        help="Only the runs the benchmark calls wrong")
    parser.add_argument("--systems", default=",".join(SYSTEMS), help="Comma separated")
    parser.add_argument("--max-usd", type=float, default=1.0,
                        help="Cap on all spending recorded in the store (default 1.00)")
    parser.add_argument("--plan", action="store_true", help="Show calls and cost, then stop")
    parser.add_argument("--offline", action="store_true", help="Saved replies only, no key")
    parser.add_argument("--store", type=Path, default=Path("recordings") / "calls.jsonl")
    parser.add_argument("--report", type=Path, help="Where to write the report")


def run(args: argparse.Namespace) -> int:
    try:
        return _run(args)
    except (ConfigError, Refused) as exc:
        print(f"Could not start: {exc}")
        return 2


def _run(args: argparse.Namespace) -> int:
    names = [n.strip() for n in args.systems.split(",") if n.strip()]
    heldout = args.split == "heldout"
    if heldout and not args.final:
        raise Refused("The held-out runs are for the one final run. Add --final when frozen.")
    if heldout and (args.limit is not None or args.natural_only or args.disputed
                    or set(names) != set(SYSTEMS)):
        raise Refused("The final run takes every system and every run.")
    if heldout and args.offline and not FREEZE_PATH.is_file():
        raise Refused("The held-out runs have not been opened, so there is nothing to replay.")

    store = CallStore(args.store)
    inner = None
    needs_model = names != ["readback"]
    if args.offline or not needs_model:
        saved = list(store.entries.values())
        model = saved[-1]["requested_model"] if saved else DEFAULT_MODEL
        settings = saved[-1]["settings"] if saved else {}
    elif args.plan:
        model, settings = DEFAULT_MODEL, {}
        try:
            live = TokenFactoryClient.from_env()
            model, settings = live.model, live.settings
        except ConfigError:
            pass
    else:
        inner = TokenFactoryClient.from_env()
        model, settings = inner.model, inner.settings

    products = load_products()
    runs = select_runs(
        args.split, products, args.limit, not args.natural_only, args.disputed)
    calls, usd = estimate(runs, names, products, store, model, settings)
    natural = sum(r.fault is None for r in runs)
    print(f"{natural} natural runs, {len(runs) - natural} with injected faults")
    print(f"{calls} model calls not saved yet, likely about ${usd:.2f}; "
          f"${store.spent:.2f} spent so far, cap ${args.max_usd:.2f}")
    if args.plan:
        return 0
    if heldout and inner is not None and calls:
        if store.spent + usd * 1.2 > args.max_usd:
            raise Refused("The cap is too low to finish. Raise --max-usd before opening.")
        open_heldout(model, settings)

    client = StoredModelClient(store, model, settings, inner, args.max_usd)
    progress = print if needs_model else (lambda line: None)    # no model, no waiting
    rows, stopped = run_benchmark(
        runs, build_systems(names, products, client), client, progress)
    if not rows:
        print(f"Nothing was scored: {stopped}")
        return 1

    broken = {(r.run_id, r.fault) for r in runs
              if wrong_lines(r.before, r.after, products)}
    for row in rows:
        row["app_error"] = (row["run_id"], row["fault"]) in broken
    whole = {(r["run_id"], r["fault"]) for r in paired(rows) if r["system"] == names[0]}
    missing = len(runs) - len(whole)
    details = {
        "runs scored by every system": f"{len(whole)} of {len(runs)}"
        + ("" if not missing else " (run the same command again to fill the rest)"),
        "split": args.split, "model": model if needs_model else "none",
        "settings": json.dumps(settings), "systems": ", ".join(names),
        "prompts": f"{REQUEST_PROMPT}, {JUDGE_PROMPT}",
        "code and data fingerprint": fingerprint()[:16],
        "spent on saved replies": f"${store.spent:.3f}",
    }
    if heldout and FREEZE_PATH.is_file():
        frozen = json.loads(FREEZE_PATH.read_text(encoding="utf-8"))["fingerprint"]
        details["matches the frozen code"] = "yes" if frozen == fingerprint() else "NO"
    path = args.report or Path("recordings") / f"report-{args.split}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    labels = load_labels(label_path(args.split))
    text = markdown(rows, details, stopped, labels)
    path.write_text(text, encoding="utf-8")
    path.with_suffix(".json").write_text(
        json.dumps({"details": details, "stopped": stopped, "scores": scores(rows),
                    "rows": rows}, indent=1), encoding="utf-8")
    print()
    print(text)
    print(f"Saved to {path}")
    return 0 if stopped is None and not missing else 1
