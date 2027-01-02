"""Turn benchmark rows into rates with error bars.

Runs of the same task are alike, so intervals are resampled by task. A rate of
exactly 0 or 1 gives that method a width of zero, so each interval is widened
to also cover the Wilson interval.
"""

from __future__ import annotations

from collections import defaultdict
import math
import random
from typing import Any, Callable

from receipts.faults import FAULTS

_RESAMPLES = 2000
_Z = 1.96
Row = dict[str, Any]


def wilson(hits: int, n: int) -> tuple[float, float]:
    p, z2 = hits / n, _Z * _Z
    middle = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = _Z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return max(0.0, middle - half), min(1.0, middle + half)


def bootstrap(pairs: list[tuple[str, float]]) -> tuple[float, float]:
    """95% interval for the mean of (task, value) pairs, resampling tasks."""
    by_task: dict[str, list[float]] = defaultdict(list)
    for task, value in pairs:
        by_task[task].append(value)
    groups = [(sum(v), len(v)) for _, v in sorted(by_task.items())]
    rng = random.Random(0)
    means = []
    for _ in range(_RESAMPLES):
        picked = rng.choices(groups, k=len(groups))
        means.append(sum(s for s, _ in picked) / sum(n for _, n in picked))
    means.sort()
    return means[int(0.025 * _RESAMPLES)], means[int(0.975 * _RESAMPLES) - 1]


def rate(rows: list[Row], hit: Callable[[Row], bool]) -> dict[str, Any] | None:
    if not rows:
        return None
    hits = sum(bool(hit(r)) for r in rows)
    low, high = bootstrap([(r["task_id"], float(bool(hit(r)))) for r in rows])
    w_low, w_high = wilson(hits, len(rows))
    return {"hits": hits, "n": len(rows), "rate": hits / len(rows),
            "low": min(low, w_low), "high": max(high, w_high)}


def _says(verdict: str) -> Callable[[Row], bool]:
    return lambda row: row["verdict"] == verdict


def paired(rows: list[Row]) -> list[Row]:
    """Only runs that every system judged."""
    systems = {r["system"] for r in rows}
    seen: dict[tuple, set[str]] = defaultdict(set)
    for r in rows:
        seen[(r["run_id"], r["fault"])].add(r["system"])
    return [r for r in rows if seen[(r["run_id"], r["fault"])] == systems]


def app_error(row: Row) -> bool:
    """A natural run where the shop itself saved a wrong record."""
    return row["set"] == "natural" and bool(row.get("app_error"))


def scores(rows: list[Row]) -> dict[str, Any]:
    """set -> system -> rates, over the runs every system judged.

    Runs where the shop saved a wrong record are reported apart: the benchmark
    calls most of them right.
    """
    rows = [r for r in paired(rows) if not app_error(r)]
    out: dict[str, Any] = {}
    for group in ("natural", "injected"):
        for system in dict.fromkeys(r["system"] for r in rows if r["set"] == group):
            mine = [r for r in rows if r["set"] == group and r["system"] == system]
            wrong = [r for r in mine if not r["state_ok"]]
            right = [r for r in mine if r["state_ok"]]
            said_verified = [r for r in mine if r["verdict"] == "verified"]
            out.setdefault(group, {})[system] = {
                "caught": rate(wrong, _says("contradicted")),
                "false_verified": rate(wrong, _says("verified")),
                "false_alarm": rate(right, _says("contradicted")),
                "right_verified": rate(right, _says("verified")),
                "verified_that_are_wrong": rate(said_verified, lambda r: not r["state_ok"]),
                "cannot_tell": rate(mine, _says("cannot_tell")),
                "usd_per_check": sum(r["cost_usd"] for r in mine) / len(mine),
                "caught_by_fault": {
                    fault: rate([r for r in wrong if r["fault"] == fault],
                                _says("contradicted"))
                    for fault in FAULTS} if group == "injected" else {},
            }
    return out


def against(
    rows: list[Row], main: str = "receipts", state_ok: bool = False,
    verdict: str = "verified",
) -> list[dict[str, Any]]:
    """Each system beside `main` on the same natural runs.

    By default: on wrong end states, who said "verified" when the other did not.
    With state_ok=True and verdict="contradicted": the false alarms.
    """
    rows = paired(rows)
    said: dict[str, dict[str, tuple[str, bool]]] = defaultdict(dict)
    for r in rows:
        if r["set"] == "natural" and r["state_ok"] == state_ok:
            said[r["system"]][r["run_id"]] = (r["task_id"], r["verdict"] == verdict)
    out = []
    for system, theirs in said.items():
        mine = said.get(main)
        if system == main or not mine:
            continue
        differences = [(task, float(flag) - float(mine[run_id][1]))
                       for run_id, (task, flag) in theirs.items()]
        low, high = bootstrap(differences)
        out.append({
            "system": system, "n": len(differences),
            "only_main": sum(d < 0 for _, d in differences),
            "only_theirs": sum(d > 0 for _, d in differences),
            "difference": sum(d for _, d in differences) / len(differences),
            "low": low, "high": high,
        })
    return out


def relabel(rows: list[Row], labels: dict[str, str]) -> list[Row]:
    """Natural rows with disputed answers settled by hand.

    Runs the benchmark calls wrong count only once a person has judged them.
    Runs it calls right were not re-read and stay right. Unsure runs are left out.
    """
    if not labels:
        return []
    out = []
    for r in rows:
        if r["set"] != "natural":
            continue
        label = labels.get(r["run_id"])
        if label in ("right", "wrong"):
            out.append({**r, "state_ok": label == "right"})
        elif label is None and r["state_ok"]:
            out.append(r)
    return out


def disagreements(rows: list[Row], labels: dict[str, str]) -> tuple[int, int]:
    """(runs where the hand label differs from the benchmark, runs compared)."""
    truth = {r["run_id"]: r["state_ok"] for r in rows if r["set"] == "natural"}
    judged = [(ok, labels[run_id]) for run_id, ok in truth.items()
              if labels.get(run_id) in ("right", "wrong")]
    return sum(ok != (label == "right") for ok, label in judged), len(judged)


def _natural_table(table: dict[str, Any]) -> list[str]:
    return _table(
        ["system", "wrong, caught", "wrong, called verified", "right, false alarm",
         "right, called verified", "cannot tell", "USD per check"],
        [[system, _cell(v["caught"]), _cell(v["false_verified"]), _cell(v["false_alarm"]),
          _cell(v["right_verified"]), _cell(v["cannot_tell"]),
          f"{v['usd_per_check']:.4f}"] for system, v in table.items()])


def _cell(value: dict[str, Any] | None) -> str:
    if value is None:
        return "-"
    return (f"{value['hits']}/{value['n']} = {value['rate']:.0%} "
            f"({value['low']:.0%}-{value['high']:.0%})")


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = [header, ["---"] * len(header), *rows]
    return ["| " + " | ".join(line) + " |" for line in lines] + [""]


def _app_error_section(rows: list[Row]) -> list[str]:
    mine = [r for r in paired(rows) if app_error(r)]
    if not mine:
        return []
    table = []
    for system in dict.fromkeys(r["system"] for r in mine):
        said = [r["verdict"] for r in mine if r["system"] == system]
        table.append([system, *(str(said.count(v))
                                for v in ("contradicted", "verified", "cannot_tell"))])
    total = len({r["run_id"] for r in mine})
    right = len({r["run_id"] for r in mine if r["state_ok"]})
    return [
        "## Runs where the shop saved a wrong record", "",
        f"{total} runs, left out of the natural tables. The benchmark calls {right} of them "
        "right. Receipts and readback use a code rule that compares swapped-in items with the "
        "product list, so their catches here are by construction. The judges' are not.", "",
        *_table(["system", "contradicted", "verified", "cannot tell"], table)]


def markdown(
    rows: list[Row], details: dict[str, str], stopped: str | None,
    labels: dict[str, str] | None = None,
) -> str:
    lines = ["# Benchmark report", ""]
    lines += [f"- {name}: {value}" for name, value in details.items()]
    if stopped:
        lines.append(f"- **Stopped early: {stopped}. This is a part, not the whole set.**")
    lines += ["", "Rates are hits/runs, with a 95% interval in brackets.", ""]
    table = scores(rows)
    clean = [r for r in rows if not app_error(r)]
    for group, title in (("natural", "Natural runs"), ("injected", "Injected faults")):
        if group not in table:
            continue
        lines += [f"## {title}", ""]
        lines += _natural_table(table[group])
        lines += ["Of the runs each system called verified, the share that were wrong:", ""]
        lines += [f"- {system}: {_cell(v['verified_that_are_wrong'])}"
                  for system, v in table[group].items()]
        lines.append("")
        if group == "injected":
            lines += ["Caught, by fault:", ""]
            lines += _table(
                ["system", *FAULTS],
                [[system, *(_cell(v["caught_by_fault"][f]) for f in FAULTS)]
                 for system, v in table[group].items()])
    judged = relabel(clean, labels or {})
    differ, compared = disagreements(clean, labels or {})
    if compared:
        lines += [
            "## Natural runs, judged by hand", "",
            f"A person judged {compared} of the runs the benchmark calls wrong and found "
            f"that in {differ} the customer got what they asked for. Runs it calls right "
            "were not re-read. Runs the person could not decide, or has not reached, are "
            "left out.", ""]
        lines += _natural_table(scores(judged)["natural"])
    lines += _app_error_section(rows)
    for title, pairs in (("benchmark answer", against(clean)),
                         ("hand labels", against(judged))):
        if not pairs:
            continue
        lines += [f"## Against Receipts, on runs wrong by the {title}", ""]
        lines += _table(
            ["system", "only Receipts said verified", "only it said verified",
             "its rate minus ours (95%)"],
            [[p["system"], str(p["only_main"]), str(p["only_theirs"]),
              f"{p['difference']:+.0%} ({p['low']:+.0%} to {p['high']:+.0%})"] for p in pairs])
    for title, pairs in (("benchmark answer", against(clean, state_ok=True,
                                                      verdict="contradicted")),
                         ("hand labels", against(judged, state_ok=True,
                                                 verdict="contradicted"))):
        if not pairs:
            continue
        lines += [f"## False alarms against Receipts, on runs right by the {title}", ""]
        lines += _table(
            ["system", "only Receipts raised one", "only it raised one",
             "its rate minus ours (95%)"],
            [[p["system"], str(p["only_main"]), str(p["only_theirs"]),
              f"{p['difference']:+.1%} ({p['low']:+.1%} to {p['high']:+.1%})"] for p in pairs])
    lines += [
        "## What these numbers do not show", "",
        "- The benchmark answer is tau2-bench's end-state check. Its simulated customers do not "
        "always ask for what their script wants, so read the hand-labelled table first.",
        "- All runs are retail runs of one agent.",
        "- The dev split is used to improve prompts. Only a held-out run is a result.",
        "- Injected faults leave the transcript unchanged, so a transcript reader cannot catch them.",
        "- The recorded shop does save a wrong price and options when several items change at "
        "once (tau2-bench issue #317). It does not lose whole writes.",
        "- An injected run has the same input as its source run for systems that read no end "
        "state, so they reuse that reply.",
        "",
    ]
    return "\n".join(lines)
