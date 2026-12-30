"""The collection report: how many days each carrier takes to pay.

The figure a site argues about on the phone is days, not money: an account that pays in
thirty days and one that pays in ninety both settle, and only the second one is a problem.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    money,
    table,
    write_json,
    write_new,
)
from bayline.domain.reports_collection import CarrierCollection
from bayline.services.reports_collection import (
    collection_csv,
    collection_months_report,
    collection_quarters_report,
    collection_report,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report collection``."""

    parser = actions.add_parser(
        "collection", help="how many days each carrier takes to pay its invoices"
    )
    reports_shared.add_window(parser)
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="cut the days by the quarter the money landed in",
    )
    parser.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut the days by the month the money landed in",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    parser.add_argument(
        "--export", default=None, dest="export_path", help="write the paid invoices as CSV"
    )
    parser.set_defaults(handler=collection)


def collection(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print the carriers' collection speed, or the invoices behind it."""

    start = local_instant(context, args.start)
    end = local_instant(context, args.end)
    found = collection_report(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        carrier_id=args.carrier_id,
    )
    if args.export_path is not None:
        target = Path(args.export_path)
        write_new(target, collection_csv(found), force=getattr(args, "force", False))
        out.write(f"wrote the paid invoices to {target}\n")
        return int(ExitStatus.OK)
    reports_shared.one_cut(args, "--by-month", "--by-quarter")
    if args.by_month or args.by_quarter:
        return _by_period(context, args, out, start=start, end=end)
    if context.as_json:
        return write_json(
            out,
            {
                "invoices": len(found.rows),
                "total_cents": found.total_cents,
                "average_days": round(found.average_days, 2),
                "weighted_days": round(found.weighted_days, 2),
                "carriers": [
                    {
                        "carrier_id": row.carrier_id,
                        "invoices": row.invoices,
                        "total_cents": row.total_cents,
                        "average_days": round(row.average_days, 2),
                        "weighted_days": round(row.weighted_days, 2),
                        "fastest_days": round(row.fastest_days, 2),
                        "slowest_days": round(row.slowest_days, 2),
                    }
                    for row in found.carriers
                ],
            },
        )
    if not found.carriers:
        out.write("no invoice was paid in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "INVOICES", "PAID", "AVG DAYS", "BY MONEY", "SLOWEST"),
            [_cells(context, row) for row in found.carriers],
        )
        + "\n"
    )
    out.write(
        f"{len(found.rows)} invoices, {money(found.total_cents)} paid, "
        f"{found.average_days:.1f} days on average, {found.weighted_days:.1f} by money\n"
    )
    return int(ExitStatus.OK)


def _cells(context: Context, row: CarrierCollection) -> tuple[str, ...]:
    return (
        reports_shared.carrier_code(context, row.carrier_id),
        str(row.invoices),
        money(row.total_cents),
        f"{row.average_days:.1f}",
        f"{row.weighted_days:.1f}",
        f"{row.slowest_days:.1f}",
    )


def _by_period(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    start: datetime,
    end: datetime,
) -> int:
    """The days-to-pay trend: is this site getting paid slower than it was?"""

    reader = collection_quarters_report if args.by_quarter else collection_months_report
    months = reader(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        carrier_id=args.carrier_id,
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": row.month_start.isoformat(),
                    "invoices": row.invoices,
                    "total_cents": row.total_cents,
                    "average_days": round(row.average_days, 2),
                    "weighted_days": round(row.weighted_days, 2),
                }
                for row in months
            ],
        )
    if not months:
        out.write("no invoice was paid in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "INVOICES", "PAID", "AVG DAYS", "BY MONEY"),
            [
                (
                    row.month_start.isoformat(),
                    str(row.invoices),
                    money(row.total_cents),
                    f"{row.average_days:.1f}",
                    f"{row.weighted_days:.1f}",
                )
                for row in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)
