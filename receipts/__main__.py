"""CLI entrypoint for `python -m receipts`."""

from __future__ import annotations

import argparse
import sys

from receipts.demo import run_demo
from receipts.live import run_live
from receipts.live_github import run_live_github
from receipts.live_gmail import run_live_gmail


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

    args = parser.parse_args(argv)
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
