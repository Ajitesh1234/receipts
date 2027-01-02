"""CLI entrypoint for `python -m receipts`."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from receipts import benchmark_cli
from receipts.compiler import CompileError, compile_claims
from receipts.composio_client import ConfigError
from receipts.demo import run_demo
from receipts.github_source import DEFAULT_TESTBED_REPO
from receipts.live import run_live
from receipts.live_github import run_live_github
from receipts.live_gmail import run_live_gmail
from receipts.labels import (
    import_answers, label_path, run_agreement, run_label, valid_name,
)
from receipts.model_client import ModelError, RecordingModelClient, TokenFactoryClient
from receipts.preflight import preflight
from receipts.publish import run_publish
from receipts.source_check import run_source
from receipts.ceiling import ceiling
from receipts.faults import injected_runs
from receipts.judge import PROMPT_VERSION as JUDGE_PROMPT, judge_system
from receipts.request_compiler import PROMPT_VERSION as REQUEST_PROMPT
from receipts.request_eval import evaluate, receipts_system
from receipts.tau2_data import failure_summary, load_products, load_runs
from receipts.vacuity import run_vacuity
from receipts.web_export import export as export_web


def run_compile(task: str, report: str) -> int:
    """Show the claims the model reads out of an agent report."""
    try:
        model = TokenFactoryClient.from_env()
        result = compile_claims(task, report, DEFAULT_TESTBED_REPO, model)
    except (ConfigError, ModelError, CompileError) as exc:
        print(f"Could not compile: {exc}")
        return 2
    claims = [claim.to_dict() for claim in result.claims]
    print(json.dumps({"claims": claims, "unsupported": result.unsupported}, indent=2))
    return 0


SYSTEMS = ("receipts", "judge-transcript", "judge-state")


def eval_runs(injected: bool) -> list:
    """Dev runs only: the natural ones, or the same runs with faults injected."""
    runs = load_runs()
    return injected_runs(runs, load_products()) if injected else runs


def run_request_eval(system: str, limit: int, include_agent: bool, injected: bool) -> int:
    """Score one system on dev runs. Held-out runs stay untouched."""
    try:
        client = TokenFactoryClient.from_env()
    except ConfigError as exc:
        print(f"Could not start: {exc}")
        return 2
    name = system if include_agent or system != "receipts" else "receipts-user-only"
    if injected:
        name += "-injected"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = Path("recordings") / f"{name}-{stamp}.jsonl"
    model = RecordingModelClient(client, path)
    products = load_products()
    if system == "receipts":
        decide = receipts_system(products, model, include_agent)
        prompt = REQUEST_PROMPT
    else:
        decide = judge_system(products, model, system == "judge-state")
        prompt = JUDGE_PROMPT
    counts = evaluate(eval_runs(injected)[:limit], decide, results=path.with_suffix(".verdicts.jsonl"))
    print(f"system {name}, prompt {prompt}")
    for key, count in counts.items():
        print(f"{key:<22}{count:>8}")
    return 0 if counts["no_reply"] == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="receipts")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("demo", help="Run Milestone 1 contradicted and verified scenarios")

    live = subparsers.add_parser(
        "live-github", help="Check that you created an issue in the test repo"
    )
    live.add_argument("--title", required=True, help="Text the new issue title contains")
    live.add_argument("--label", action="append", default=[], help="Required label (repeatable)")

    mail = subparsers.add_parser(
        "live-gmail", help="Check that an email was sent from the test account"
    )
    mail.add_argument("--to", required=True, help="Recipient address")
    mail.add_argument("--subject", required=True, help="Text the subject contains")

    both = subparsers.add_parser("live", help="Check several claims in one run")
    both.add_argument(
        "--email", nargs=2, action="append", default=[], metavar=("TO", "SUBJECT"),
        help="Claimed sent email (repeatable)",
    )
    both.add_argument(
        "--issue", action="append", default=[], metavar="TITLE",
        help="Claimed new issue (repeatable)",
    )
    both.add_argument(
        "--source", nargs=2, action="append", default=[], metavar=("URL", "QUOTE"),
        help="Words the agent says a page states, checked through Tavily (repeatable)",
    )
    both.add_argument("--save", type=Path, help="Also write the receipt to this file")

    comp = subparsers.add_parser("compile", help="Read claims out of an agent report")
    comp.add_argument("--task", required=True, help="What the agent was asked to do")
    comp.add_argument("--report", required=True, help="What the agent said it did")

    vac = subparsers.add_parser("vacuity", help="Have the model write checks and test them")
    vac.add_argument("--n", type=int, default=50, help="How many checks (1-50)")

    tau = subparsers.add_parser("tau2", help="Count how recorded tau2 retail runs failed")
    tau.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")

    top = subparsers.add_parser("ceiling", help="Request check with perfect facts, on dev runs")
    top.add_argument("--injected", action="store_true", help="Use runs with injected faults")
    req = subparsers.add_parser("request-eval", help="Score a system on dev runs")
    req.add_argument("--system", choices=SYSTEMS, default="receipts")
    req.add_argument("--limit", type=int, default=5, help="How many dev runs")
    req.add_argument("--injected", action="store_true", help="Use runs with injected faults")
    req.add_argument("--user-only", action="store_true", help="Hide the agent's messages from receipts")

    bench = subparsers.add_parser("benchmark", help="Score all systems, with a spending cap")
    benchmark_cli.add_arguments(bench)

    subparsers.add_parser("preflight", help="Check the model works before a benchmark")

    src = subparsers.add_parser("source", help="Check that a cited page says the quoted words")
    src.add_argument("--url", required=True)
    src.add_argument("--quote", required=True, help="The words the agent says the page has")
    src.add_argument("--save", type=Path, help="Also write the receipt to this file")

    pub = subparsers.add_parser("publish", help="Post a receipt as an issue, after you approve")
    pub.add_argument("file", type=Path, help="File holding the receipt")

    lab = subparsers.add_parser("label", help="Judge runs by hand, blind")
    lab.add_argument("--split", choices=["dev", "heldout"], default="dev")
    lab.add_argument("--who", help="A second person's name; their answers are kept apart")
    lab.add_argument("--answers", help="Letters a second person got from docs/label.html")
    lab.add_argument("--agreement", action="store_true", help="Compare people's answers")
    lab.add_argument("--redo", help="Ask again for every run of these tasks, e.g. 3,7")

    subparsers.add_parser("web", help="Rebuild the data of the demo page")

    args = parser.parse_args(argv)
    if args.command == "web":
        return export_web()
    if args.command == "label":
        if args.agreement:
            return run_agreement(args.split)
        if args.who is not None and not valid_name(args.who):
            parser.error("--who takes lower-case letters, digits and - only")
        if args.answers is not None:
            if args.who is None:
                parser.error("--answers needs --who NAME")
            return import_answers(args.answers, args.split, args.who)
        path = None if args.who is None else label_path(args.split, args.who)
        redo = None if args.redo is None else {t.strip() for t in args.redo.split(",") if t.strip()}
        return run_label(args.split, path=path, redo=redo)
    if args.command == "source":
        return run_source(args.url, args.quote, args.save)
    if args.command == "publish":
        return run_publish(args.file)
    if args.command == "preflight":
        return preflight()
    if args.command == "benchmark":
        return benchmark_cli.run(args)
    if args.command == "ceiling":
        for name, value in ceiling(eval_runs(args.injected)).items():
            if not name.endswith("_ids"):
                print(f"{name:<18}{value:>5}")
        return 0
    if args.command == "request-eval":
        return run_request_eval(args.system, args.limit, not args.user_only, args.injected)
    if args.command == "tau2":
        for name, count in failure_summary(load_runs(split=args.split)).items():
            print(f"{name:<34}{count:>4}")
        return 0
    if args.command == "compile":
        return run_compile(args.task, args.report)
    if args.command == "vacuity":
        return run_vacuity(args.n)
    if args.command == "demo":
        print(run_demo(), end="")
        return 0
    if args.command == "live-github":
        return run_live_github(args.title, args.label)
    if args.command == "live-gmail":
        return run_live_gmail(args.to, args.subject)
    if args.command == "live":
        return run_live(args.email, args.issue, args.source, save=args.save)
    return 1


if __name__ == "__main__":
    sys.exit(main())
