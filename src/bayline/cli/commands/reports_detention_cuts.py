"""The detention cuts: by week, by month, by quarter, and per carrier per month.

The detention report can be read at four distances. They share the same rows and the same
totalling, so they sit together here and the plain report stays in `reports_detention.py`.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import window
from bayline.domain.documents_detention import (
    render_detention_months,
    render_detention_quarters,
    render_detention_weeks,
)
from bayline.services.exchange_export_detention import (
    export_detention_months,
    export_detention_quarters,
    export_detention_weeks,
)
from bayline.services.reports_detention import (
    detention_carrier_months_report,
    detention_months_report,
    detention_quarters_report,
    detention_weeks_report,
)


def _detention_by_week(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    span = window(context, args)
    weeks = detention_weeks_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **span,
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_detention_weeks(
                context.database,
                args.facility_id,
                carrier_id=args.carrier_id,
                start=span["start"],
                end=span["end"],
            ),
            args.export_path,
            "wrote the weekly detention rows",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_detention_weeks(
            weeks,
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=span["start"],
            end=span["end"],
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the weekly detention page",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "week_start": week.week_start.isoformat(),
                    "lines": week.lines,
                    "billable_minutes": week.billable_minutes,
                    "total_cents": week.total_cents,
                }
                for week in weeks
            ],
        )
    if not weeks:
        out.write("no detention was billed in this window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("WEEK OF", "LINES", "BILLED MIN", "TOTAL"),
            [
                (
                    week.week_start.isoformat(),
                    str(week.lines),
                    str(week.billable_minutes),
                    money(week.total_cents),
                )
                for week in weeks
            ],
        )
        + "\n"
    )
    out.write(f"billed in the window {money(sum(week.total_cents for week in weeks))}\n")
    return int(ExitStatus.OK)


def _detention_carrier_months(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Each carrier's billed detention, month by month."""
    reports_shared.one_output(args)

    if args.out is not None or args.export_path is not None:
        raise ValidationError("--by-carrier --by-month prints the cut; it writes no page or file")
    span = window(context, args)
    rows = detention_carrier_months_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **span,
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": row.carrier_id,
                    "month_start": row.month_start.isoformat(),
                    "lines": row.lines,
                    "billable_minutes": row.billable_minutes,
                    "total_cents": row.total_cents,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no detention was billed in this window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "MONTH", "LINES", "BILLED MIN", "TOTAL"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    row.month_start.isoformat()[:7],
                    str(row.lines),
                    str(row.billable_minutes),
                    money(row.total_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(f"billed in the window {money(sum(row.total_cents for row in rows))}\n")
    return int(ExitStatus.OK)


def _detention_by_quarter(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Detention billed quarter by quarter, for the review a site holds four times a year."""
    reports_shared.one_output(args)

    span = window(context, args)
    quarters = detention_quarters_report(
        context.database, args.facility_id, carrier_id=args.carrier_id, **span
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_detention_quarters(quarters),
            args.export_path,
            "wrote the quarterly detention rows",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_detention_quarters(
            quarters,
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=span["start"],
            end=span["end"],
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the quarterly detention page",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "quarter_start": quarter.quarter_start.isoformat(),
                    "lines": quarter.lines,
                    "billable_minutes": quarter.billable_minutes,
                    "total_cents": quarter.total_cents,
                }
                for quarter in quarters
            ],
        )
    if not quarters:
        out.write("no detention was billed in this window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("QUARTER OF", "LINES", "MINUTES", "BILLED"),
            [
                (
                    quarter.quarter_start.isoformat(),
                    str(quarter.lines),
                    str(quarter.billable_minutes),
                    money(quarter.total_cents),
                )
                for quarter in quarters
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _detention_by_month(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    span = window(context, args)
    months = detention_months_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **span,
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_detention_months(
                context.database,
                args.facility_id,
                carrier_id=args.carrier_id,
                start=span["start"],
                end=span["end"],
            ),
            args.export_path,
            "wrote the monthly detention rows",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_detention_months(
            months,
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=span["start"],
            end=span["end"],
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the monthly detention page",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "lines": month.lines,
                    "billable_minutes": month.billable_minutes,
                    "total_cents": month.total_cents,
                }
                for month in months
            ],
        )
    if not months:
        out.write("no detention was billed in this window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "LINES", "BILLED MIN", "TOTAL"),
            [
                (
                    month.month_start.isoformat()[:7],
                    str(month.lines),
                    str(month.billable_minutes),
                    money(month.total_cents),
                )
                for month in months
            ],
        )
        + "\n"
    )
    out.write(f"billed in the window {money(sum(month.total_cents for month in months))}\n")
    return int(ExitStatus.OK)
