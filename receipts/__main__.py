"""CLI entrypoint for `python -m receipts`."""

from __future__ import annotations

import argparse
import json
import sys

from receipts.compiler import CompileError, compile_claims
from receipts.composio_client import ConfigError
from receipts.demo import run_demo
from receipts.github_source import DEFAULT_TESTBED_REPO
from receipts.live import run_live
from receipts.live_github import run_live_github
from receipts.live_gmail import run_live_gmail
from receipts.model_client import ModelError, TokenFactoryClient
from receipts.tau2_data import failure_summary, load_runs
from receipts.vacuity import run_vacuity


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

    comp = subparsers.add_parser("compile", help="Read claims out of an agent report")
    comp.add_argument("--task", required=True, help="What the agent was asked to do")
    comp.add_argument("--report", required=True, help="What the agent said it did")

    vac = subparsers.add_parser("vacuity", help="Have the model write checks and test them")
    vac.add_argument("--n", type=int, default=50, help="How many checks (1-50)")

    tau = subparsers.add_parser("tau2", help="Count how recorded tau2 retail runs failed")
    tau.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")

    args = parser.parse_args(argv)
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
        return run_live(args.email, args.issue)
    return 1


if __name__ == "__main__":
    sys.exit(main())
