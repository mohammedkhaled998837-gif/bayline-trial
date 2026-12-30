"""Import and export commands.

An import that keeps some rows and refuses others is a partial answer: it exits
1, prints the report on stdout, and names every refused row on stderr. Silence
about a half-applied file is the failure mode this command exists to avoid.

The parsers that spell these commands out live in ``exchange_parsers``: this module
holds what each command does once it has been read.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_calendar_day,
    local_instant,
    non_negative_int,
    write_json,
    write_new,
)
from bayline.services.exchange_export import (
    export_appointments,
    export_gate_events,
    export_invoices,
    export_shipments,
    export_visits,
)
from bayline.services.exchange_export_advice import export_due
from bayline.services.exchange_export_held import (
    export_aging,
)
from bayline.services.exchange_export_money import (
    export_receipts,
    export_refunds,
)
from bayline.services.exchange_export_standing import (
    export_carriers,
    export_contracts,
    export_doors,
)
from bayline.services.exchange_export_statement import (
    export_statement,
)
from bayline.services.reports_collection import collection_csv, collection_report
from bayline.services.reports_free_time import free_time_csv, free_time_report
from bayline.services.reports_promises import promise_csv, promise_rows


def _report_written(context: Context, out: TextIO, target: Path) -> int:
    """Say where the file went, in the shape the caller asked for."""

    if context.as_json:
        return write_json(out, {"written": str(target)})
    out.write(f"wrote {target}\n")
    return int(ExitStatus.OK)


def _write(target: Path, text: str, *, force: bool = False) -> None:
    """Write the file the operator named, refusing to replace one that is already there."""

    write_new(target, text, force=force)


def _export_carriers(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    _write(args.target, export_carriers(context.database), force=args.force)
    return _report_written(context, out, args.target)


def _export_appointments(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_appointments(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_visits(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_visits(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_shipments(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    _write(args.target, export_shipments(context.database, args.facility_id), force=args.force)
    return _report_written(context, out, args.target)


def _export_gate_events(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_gate_events(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_invoices(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    _write(args.target, export_invoices(context.database, args.facility_id), force=args.force)
    return _report_written(context, out, args.target)


def _export_contracts(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_contracts(context.database, args.facility_id, carrier_id=args.carrier_id)
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_doors(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    _write(args.target, export_doors(context.database, args.facility_id), force=args.force)
    return _report_written(context, out, args.target)


def _export_statement(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_statement(
        context.database,
        args.carrier_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_receipts(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_receipts(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_refunds(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_refunds(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_free_time(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = free_time_report(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
        carrier_id=args.carrier_id,
    )
    _write(args.target, free_time_csv(rows), force=args.force)
    return _report_written(context, out, args.target)


def _export_promises(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = promise_rows(
        context.database,
        args.facility_id,
        start=local_calendar_day(context, args.start),
        end=local_calendar_day(context, args.end),
        carrier_id=args.carrier_id,
    )
    _write(args.target, promise_csv(rows), force=args.force)
    return _report_written(context, out, args.target)


def _export_collection(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    found = collection_report(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
        carrier_id=args.carrier_id,
    )
    _write(args.target, collection_csv(found), force=args.force)
    return _report_written(context, out, args.target)


def _export_aging(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_aging(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        by_carrier=args.by_carrier,
        carrier_id=args.carrier_id,
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)


def _export_due(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    text = export_due(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        within_days=non_negative_int(args.within),
        carrier_id=args.carrier_id,
    )
    _write(args.target, text, force=args.force)
    return _report_written(context, out, args.target)
