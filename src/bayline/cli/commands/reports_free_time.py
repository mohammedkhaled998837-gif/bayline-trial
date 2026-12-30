"""The free-time report: how much of each stay the contract's window covered.

A bill argument is nearly always about this figure, so it is printed next to the visits it
came from: a carrier that overstayed half its stays is a different conversation from one that
overstayed once in ninety.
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
    table,
    write_json,
    write_new,
)
from bayline.domain.reports_free_time import CarrierFreeTime
from bayline.services.reports_free_time import (
    free_time_csv,
    free_time_months_report,
    free_time_report,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report free-time``."""

    parser = actions.add_parser(
        "free-time", help="how much of each stay the contract's free window covered"
    )
    reports_shared.add_window(parser)
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut the window by the month each trailer arrived in",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    parser.add_argument(
        "--export", default=None, dest="export_path", help="write the carrier figures as CSV"
    )
    parser.set_defaults(handler=free_time)


def free_time(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print the free time each carrier's finished stays used."""

    start = local_instant(context, args.start)
    end = local_instant(context, args.end)
    rows = free_time_report(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        carrier_id=args.carrier_id,
    )
    if args.by_month:
        return _by_month(context, args, out, start=start, end=end)
    if args.export_path is not None:
        target = Path(args.export_path)
        write_new(target, free_time_csv(rows), force=getattr(args, "force", False))
        out.write(f"wrote the free time to {target}\n")
        return int(ExitStatus.OK)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": row.carrier_id,
                    "visits": row.visits,
                    "overstayed_visits": row.overstayed_visits,
                    "overstayed_share": round(row.overstayed_share, 3),
                    "dwell_minutes": row.dwell_minutes,
                    "free_minutes": row.free_minutes,
                    "minutes_over_free": row.minutes_over_free,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no stay finished in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "STAYS", "OVERSTAYED", "ON SITE", "FREE", "OVER FREE"),
            [_cells(context, row) for row in rows],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _cells(context: Context, row: CarrierFreeTime) -> tuple[str, ...]:
    return (
        reports_shared.carrier_code(context, row.carrier_id),
        str(row.visits),
        f"{row.overstayed_visits} ({row.overstayed_share:.0%})",
        _hours(row.dwell_minutes),
        _hours(row.free_minutes),
        _hours(row.minutes_over_free),
    )


def _hours(minutes: int) -> str:
    """Hours and minutes, because a stay is argued about in hours, not in raw minutes."""

    return f"{minutes // 60}h{minutes % 60:02d}"


def _by_month(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    start: datetime,
    end: datetime,
) -> int:
    """The month-by-month share: is the yard holding trailers longer than it used to?"""

    months = free_time_months_report(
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
                    "visits": row.visits,
                    "overstayed_visits": row.overstayed_visits,
                    "dwell_minutes": row.dwell_minutes,
                    "free_minutes": row.free_minutes,
                    "minutes_over_free": row.minutes_over_free,
                }
                for row in months
            ],
        )
    if not months:
        out.write("no stay finished in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "STAYS", "OVERSTAYED", "ON SITE", "FREE", "OVER FREE"),
            [
                (
                    row.month_start.isoformat(),
                    str(row.visits),
                    str(row.overstayed_visits),
                    _hours(row.dwell_minutes),
                    _hours(row.free_minutes),
                    _hours(row.minutes_over_free),
                )
                for row in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)
