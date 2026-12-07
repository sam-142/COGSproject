"""Command line. Thin on purpose: the logic lives elsewhere, so other interfaces
can be added later without rewriting it."""
import argparse
import os
import sys
from pathlib import Path

from auto_coder import context, core, report
from cog_transactions import load


def _path(p):
    # pixi runs tasks from the Cog root, so a relative path the user typed is
    # resolved against where they typed it (pixi sets INIT_CWD to that).
    p = Path(p)
    return p if p.is_absolute() else Path(os.environ.get("INIT_CWD", ".")) / p


def cmd_code(args):
    try:
        result = core.run(_path(args.month), _path(args.context) if args.context else None)
    except (load.ExportError, context.ContextError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
    paths = report.write(result, _path(args.out))
    print(report.summary(result))
    print("\n" + "\n".join(f"wrote {p}" for p in paths))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="auto_coder")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("code", help="match charges to the OT Vendor Subscription List and write their memos")
    p.add_argument("month", help="CSV export of the month to code")
    p.add_argument("--context", help="folder with subscription-list.xlsx (accounting's spreadsheet) and any "
                                      "settings that replace this Cog's defaults (matching.yaml)")
    p.add_argument("--out", default="output", help="where to write results (default: ./output)")
    p.set_defaults(func=cmd_code)

    args = ap.parse_args(argv)
    args.func(args)
