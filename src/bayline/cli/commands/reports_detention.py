"""The detention report and its cuts.

Detention is billed for time a trailer stood on the site, so the report can be read per
carrier, by the week the trailer left or by the month it left. All three cuts live here
because they answer the same question about the same rows.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import Context, ValidationError, money
from bayline.cli.commands.reports_detention_cuts import (
    _detention_by_month,
    _detention_by_quarter,
    _detention_by_week,
    _detention_carrier_months,
)
from bayline.cli.commands.reports_shared import add_window, render_rows, window
from bayline.domain.detention_reports import DetentionSummary
from bayline.services.reports_detention import (
    detention_report,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the detention report to the ``report`` group."""

    detention = actions.add_parser("detention", help="detention billed per carrier")
    add_window(detention)
    detention.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    detention.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="group by the month the trailer left",
    )
    detention.add_argument(
        "--by-week", action="store_true", dest="by_week", help="group by the week the trailer left"
    )
    detention.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="group by the calendar quarter the trailer left",
    )
    detention.add_argument(
        "--by-carrier",
        action="store_true",
        dest="by_carrier_rows",
        help="with --by-month, cut each carrier's detention month by month",
    )
    detention.add_argument(
        "--out", default=None, help="write the weekly view as a page instead of a table"
    )
    detention.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    detention.add_argument(
        "--export", default=None, dest="export_path", help="write the weekly view as CSV"
    )
    detention.set_defaults(handler=_detention)


def _detention(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.by_quarter and (args.by_week or args.by_month):
        raise ValidationError("give --by-quarter, --by-week or --by-month, not more than one")
    if args.by_quarter:
        return _detention_by_quarter(context, args, out)
    if args.by_week and args.by_month:
        raise ValidationError("give --by-week or --by-month, not both")
    if args.by_carrier_rows and not args.by_month:
        raise ValidationError("--by-carrier is read with --by-month; give both or neither")
    if args.by_carrier_rows:
        return _detention_carrier_months(context, args, out)
    if args.by_week:
        return _detention_by_week(context, args, out)
    if args.by_month:
        return _detention_by_month(context, args, out)
    rows = detention_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **window(context, args),
    )
    return render_rows(
        context,
        out,
        rows,
        _detention_payload,
        ("CARRIER", "INVOICES", "LINES", "BILLED MIN", "TOTAL"),
        cells=lambda row: (
            reports_shared.carrier_code(context, row.carrier_id),
            str(row.invoices),
            str(row.lines),
            str(row.billable_minutes),
            money(row.total_cents),
        ),
    )


def _detention_payload(row: DetentionSummary) -> dict[str, object]:
    return {
        "carrier_id": row.carrier_id,
        "invoices": row.invoices,
        "lines": row.lines,
        "billable_minutes": row.billable_minutes,
        "total_cents": row.total_cents,
    }
