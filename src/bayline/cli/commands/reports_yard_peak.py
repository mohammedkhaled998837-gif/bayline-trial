"""The load profile: booked minutes against the minutes the doors were open.

`report peak` answers one question in two shapes, summed over a range or split by weekday,
and both shapes read the same two service calls. They sit together here so the pair of
handlers stays beside the columns they print.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_payloads
from bayline.cli.commands.kit import Context, write_page
from bayline.cli.commands.reports_shared import render_rows, window
from bayline.domain.hours import WEEKDAY_NAMES
from bayline.services.exchange_export_doors import export_peak, export_peak_weekdays
from bayline.services.reports_doors import peak_report, weekday_report


def _peak(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.by_weekday:
        return _peak_by_weekday(context, args, out)
    rows = [
        row
        for row in peak_report(context.database, args.facility_id, **window(context, args))
        if row.open_minutes > 0
    ]
    if args.export_path is not None:
        return write_page(
            out,
            export_peak(rows),
            args.export_path,
            "wrote the load profile",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.peak_payload,
        ("HOUR", "OPEN MIN", "BOOKED MIN", "USE"),
        cells=lambda row: (
            f"{row.hour:02d}:00",
            str(row.open_minutes),
            str(row.booked_minutes),
            f"{row.use_percent}%",
        ),
    )


def _peak_by_weekday(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    period = window(context, args)
    rows = [
        (weekday, load)
        for weekday, load in weekday_report(context.database, args.facility_id, **period)
        if load.open_minutes > 0
    ]
    if args.export_path is not None:
        return write_page(
            out,
            export_peak_weekdays(rows),
            args.export_path,
            "wrote the load profile",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        lambda row: {
            "weekday": row[0],
            "day": WEEKDAY_NAMES[row[0]],
            "hour": row[1].hour,
            "open_minutes": row[1].open_minutes,
            "booked_minutes": row[1].booked_minutes,
            "use_percent": row[1].use_percent,
        },
        ("DAY", "HOUR", "OPEN MIN", "BOOKED MIN", "USE"),
        cells=lambda row: (
            WEEKDAY_NAMES[row[0]],
            f"{row[1].hour:02d}:00",
            str(row[1].open_minutes),
            str(row[1].booked_minutes),
            f"{row[1].use_percent}%",
        ),
    )
