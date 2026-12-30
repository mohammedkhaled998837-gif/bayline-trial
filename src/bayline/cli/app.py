"""Command assembly and the process exit contract.

``main`` is the only place that decides a process exit status: a handler returns
an :class:`ExitStatus`, a typed failure carries its own status, and anything
unexpected becomes an internal failure with status 2 rather than a traceback.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import TextIO

import bayline.cli.commands.appointments as appointments_commands
import bayline.cli.commands.audit as audit_commands
import bayline.cli.commands.carriers as carrier_commands
import bayline.cli.commands.contracts as contract_commands
import bayline.cli.commands.credits as credit_commands
import bayline.cli.commands.database as database_commands
import bayline.cli.commands.disputes as dispute_commands
import bayline.cli.commands.doors as door_commands
import bayline.cli.commands.errors as error_commands
import bayline.cli.commands.exchange_parsers as exchange_commands
import bayline.cli.commands.facilities as facility_commands
import bayline.cli.commands.gate as gate_commands
import bayline.cli.commands.health as health_commands
import bayline.cli.commands.invoices as invoice_commands
import bayline.cli.commands.metrics as metric_commands
import bayline.cli.commands.money as money_commands
import bayline.cli.commands.payments as payment_commands
import bayline.cli.commands.refunds as refund_commands
import bayline.cli.commands.reports as report_commands
import bayline.cli.commands.shipments as shipment_commands
import bayline.cli.commands.templates as template_commands
from bayline import __version__
from bayline.cli.context import Context
from bayline.cli.render import dump
from bayline.cli.zone import DEFAULT_ZONE, ENV_VAR
from bayline.cli.zone import resolve as resolve_zone
from bayline.error_reporting import DISABLED, Reporter, log_path_for
from bayline.error_reporting import ENV_VAR as SENTRY_ENV_VAR
from bayline.error_reporting import configure as configure_error_reporting
from bayline.errors import BaylineError, ExitStatus, StorageError
from bayline.observability import bind_context, clear_context, configure_logging
from bayline.store.db import Database

INTERNAL_FAILURE = "E_INTERNAL"
DEFAULT_ACTOR = "operator"


def build_parser() -> argparse.ArgumentParser:
    """Build the full command tree."""

    parser = argparse.ArgumentParser(
        prog="bayline",
        description="Dock appointment scheduling and detention billing.",
    )
    parser.add_argument("--version", action="version", version=f"bayline {__version__}")
    parser.add_argument(
        "--db",
        type=Path,
        help="path to the site database (default: $BAYLINE_DB)",
    )
    parser.add_argument(
        "--actor",
        default=None,
        help=f"who is making the change, recorded in the audit trail (default: $BAYLINE_ACTOR "
        f"or '{DEFAULT_ACTOR}')",
    )
    parser.add_argument(
        "--timezone",
        default=None,
        help=f"IANA zone used to read and print wall-clock times (default: ${ENV_VAR}, or the "
        f"zone of the site the command works on; '{DEFAULT_ZONE}' when neither is known)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable JSON instead of a table",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    for module in (
        database_commands,
        facility_commands,
        door_commands,
        carrier_commands,
        contract_commands,
        credit_commands,
        shipment_commands,
        template_commands,
        appointments_commands,
        gate_commands,
        invoice_commands,
        dispute_commands,
        report_commands,
        exchange_commands,
        health_commands,
        error_commands,
        metric_commands,
        payment_commands,
        refund_commands,
        money_commands,
        audit_commands,
    ):
        module.register(subparsers)
    return parser


@lru_cache(maxsize=1)
def running_parser() -> argparse.ArgumentParser:
    """The command tree a running process parses with, built once.

    Assembling the tree costs about as much as running the command that uses it, and a
    process that runs one command paid for it every time; a test run, which executes
    hundreds of commands in one process, paid that price for the whole suite. The tree
    is never mutated after it is built, so one copy serves every call.
    """

    return build_parser()


def main(
    argv: Sequence[str] | None = None,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run one command and return its exit status."""

    stdout = out or sys.stdout
    stderr = err or sys.stderr
    logger = configure_logging(stream=stderr)
    parser = running_parser()
    words = list(argv) if argv is not None else sys.argv[1:]
    try:
        args = parser.parse_args(words)
    except BaylineError as error:
        # A converter refuses a bad value the same way the domain does, so the
        # caller gets the documented code and status instead of a traceback.
        _report(error, as_json="--json" in words, out=stdout, err=stderr)
        return int(error.exit_status)
    actor = args.actor or os.environ.get("BAYLINE_ACTOR", DEFAULT_ACTOR)
    clear_context()
    bind_context(actor=actor, command=args.command or "help")
    logger.debug("command parsed")
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help(stdout)
        return int(ExitStatus.OK)

    reporter: Reporter = DISABLED
    try:
        reporter = configure_error_reporting(
            os.environ.get(SENTRY_ENV_VAR),
            release=__version__,
            log_path=log_path_for(args.db or os.environ.get("BAYLINE_DB")),
        )
        with _open_database(args) as database:
            zone = resolve_zone(
                database,
                requested=args.timezone,
                facility_id=getattr(args, "facility_id", None),
            )
            context = Context(database=database, actor=actor, zone=zone, as_json=args.json)
            return int(handler(context, args, stdout))
    except BaylineError as error:
        _report(error, as_json=args.json, out=stdout, err=stderr)
        return int(error.exit_status)
    except Exception as error:
        logger.error("command failed unexpectedly", error=type(error).__name__)
        reporter.capture(error)
        stderr.write(f"{INTERNAL_FAILURE}: {error}\n")
        return int(ExitStatus.UNUSABLE)


def _open_database(args: argparse.Namespace) -> Database:
    """Open the database a command works on.

    ``db init`` is the one command that creates its target, so it names the file
    through ``--path`` and this function is allowed to bring it into existence.
    Every other command refuses a path that does not already hold a database.
    """

    if not getattr(args, "needs_database", True):
        return Database.in_memory()
    if getattr(args, "create_database", False):
        target = Path(args.path)
        if target.exists():
            raise StorageError(f"database {target} already exists; refusing to overwrite it")
        return Database.open(target)
    configured = args.db or os.environ.get("BAYLINE_DB")
    if configured is None:
        raise StorageError("no database configured; pass --db or set BAYLINE_DB")
    database_path = Path(configured)
    if not database_path.exists():
        raise StorageError(f"database {database_path} does not exist; run 'bayline db init' first")
    return Database.open(database_path)


def _report(error: BaylineError, *, as_json: bool, out: TextIO, err: TextIO) -> None:
    payload = error.report().to_payload()
    if as_json:
        out.write(dump(payload) + "\n")
    else:
        err.write(f"{error.code}: {error.message}\n")
        for detail in error.details:
            err.write(f"  {detail.field}: {detail.reason}\n")


if __name__ == "__main__":  # pragma: no cover - exercised through the console script
    raise SystemExit(main())
