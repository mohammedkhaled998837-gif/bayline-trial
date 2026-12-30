"""Errors command: read the crash log the site keeps for itself.

The log is written by the crash handler on every unexpected failure, so this is
the command an operator runs the morning after something went wrong unattended:
it answers "did anything crash, and what" without an account, a network or a
tracker.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import Context, table, write_json
from bayline.cli.parsing import positive_int
from bayline.cli.render import emit_line
from bayline.error_reporting import DEFAULT_LIMIT, log_path_for, read_log
from bayline.errors import StorageError


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``errors`` command group."""

    group = subparsers.add_parser("errors", help="read the crashes the site recorded for itself")
    actions = group.add_subparsers(dest="errors_command", metavar="ACTION")

    log = actions.add_parser("log", help="list the unexpected failures, newest first")
    log.add_argument(
        "--limit",
        type=positive_int,
        default=DEFAULT_LIMIT,
        help=f"how many of the newest entries to show (default: {DEFAULT_LIMIT})",
    )
    log.set_defaults(handler=_log, needs_database=False)


def _log(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    path = _log_path(args)
    failures = read_log(path, limit=args.limit)
    if context.as_json:
        return write_json(
            out,
            {
                "path": str(path),
                "count": len(failures),
                "failures": [failure.to_payload() for failure in failures],
            },
        )
    if not failures:
        return emit_line(out, f"no unexpected failures recorded in {path}")
    rows = [[failure.at, failure.error, failure.message] for failure in failures]
    out.write(table(["WHEN", "ERROR", "MESSAGE"], rows) + "\n")
    return emit_line(out, f"\n{len(failures)} newest of {path}")


def _log_path(args: argparse.Namespace) -> Path:
    """The log this site writes, from the same selector the crash handler uses."""

    path = log_path_for(args.db)
    if path is None:
        raise StorageError("no database configured; pass --db or set BAYLINE_DB")
    return path
