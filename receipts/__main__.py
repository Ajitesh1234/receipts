"""CLI entrypoint for `python -m receipts`."""

from __future__ import annotations

import argparse
import sys

from receipts.demo import run_demo
from receipts.live_github import run_live_github


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="receipts")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("demo", help="Run Milestone 1 contradicted and verified scenarios")

    live = subparsers.add_parser(
        "live-github", help="Check that you created an issue in the test repo"
    )
    live.add_argument("--title", required=True, help="Text the new issue title contains")
    live.add_argument("--label", action="append", default=[], help="Required label (repeatable)")

    args = parser.parse_args(argv)
    if args.command == "demo":
        print(run_demo(), end="")
        return 0
    if args.command == "live-github":
        return run_live_github(args.title, args.label)
    return 1


if __name__ == "__main__":
    sys.exit(main())
