"""CLI entrypoint for `python -m receipts`."""

from __future__ import annotations

import argparse
import sys

from receipts.demo import run_demo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="receipts")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("demo", help="Run Milestone 1 contradicted and verified scenarios")

    args = parser.parse_args(argv)
    if args.command == "demo":
        print(run_demo(), end="")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
