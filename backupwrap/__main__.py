"""Command line: python -m backupwrap {status,check,probe} [--demo | --config FILE]"""

import argparse
import getpass
import sys

from .common import SourceError
from .core import check, collect, demo_sources, load_sources, probe


def main(argv=None):
    parser = argparse.ArgumentParser(prog="backupwrap")
    parser.add_argument("command", choices=["status", "check", "probe"])
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--demo", action="store_true", help="use made-up sample jobs")
    args = parser.parse_args(argv)

    try:
        sources = demo_sources() if args.demo else load_sources(
            args.config, ask=getpass.getpass if sys.stdin.isatty() else None,
            read_only=args.command in ("check", "probe"),
        )
    except SourceError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    if args.command == "check":
        lines, passed = check(sources)
        print("\n".join(lines))
        return 0 if passed else 2

    if args.command == "probe":
        print("\n".join(probe(sources)))
        return 0

    report = collect(sources)
    for name, source in report["sources"].items():
        if not source["ok"]:
            print(f"UNREADABLE  {name}: {source['error']}")
    for job in report["jobs"]:
        print(f"{job['state']:<9} {job['source']:<10} {job['name']}")
    print(", ".join(f"{k}: {v}" for k, v in report["summary"].items() if v))
    # Exit codes for schedulers: 2 = a server unreadable, 1 = failed jobs, 0 = otherwise.
    if not all(s["ok"] for s in report["sources"].values()):
        return 2
    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
