"""The monthly cut of the cash report.

`report cash` answers what moved in a period, row by row. A bookkeeper closing a month wants
the same rows added up per calendar month, in the site's own clock, so that cut lives here
and the period report stays about the period.
"""

from __future__ import annotations

import argparse
from typing import TextIO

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
from bayline.domain.documents_position_dues import render_cash_months
from bayline.services.reports_refunds import cash_months, cash_quarters


def add_month_flag(cash: argparse.ArgumentParser) -> None:
    """Add the monthly cut to the cash report's own parser."""

    cash.add_argument(
        "--by-month", action="store_true", dest="by_month", help="group the period by month"
    )
    cash.add_argument("--out", default=None, help="with --by-month, write the month cut as a page")
    cash.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    cash.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="group the period by calendar quarter",
    )


def quarters_report(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The cash report cut into calendar quarters, as a table or as JSON."""

    if args.out is not None:
        raise ValidationError(
            "--by-quarter: the quarter cut is a table or JSON; --out writes the month page"
        )
    quarters = cash_quarters(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        kind=args.kind,
        **window(context, args),
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "quarter_start": quarter.month_start.isoformat(),
                    "receipts_cents": quarter.receipts_cents,
                    "refunds_cents": quarter.refunds_cents,
                    "net_cents": quarter.net_cents,
                    "held_cents": quarter.held_cents,
                }
                for quarter in quarters
            ],
        )
    if not quarters:
        out.write("no money moved in this period\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("QUARTER", "IN", "OUT", "NET", "HELD"),
            [
                (
                    quarter.month_start.isoformat()[:7],
                    money(quarter.receipts_cents),
                    money(quarter.refunds_cents),
                    money(quarter.net_cents),
                    money(quarter.held_cents),
                )
                for quarter in quarters
            ],
        )
        + "\n"
    )
    out.write(
        f"net for the period {money(sum(quarter.net_cents for quarter in quarters))}, "
        f"held {money(sum(quarter.held_cents for quarter in quarters))}\n"
    )
    return int(ExitStatus.OK)


def months_report(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The cash report cut into calendar months, as a table or as JSON."""

    months = cash_months(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        kind=args.kind,
        **window(context, args),
    )
    if args.out is not None:
        page = render_cash_months(
            months,
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=window(context, args)["start"],
            end=window(context, args)["end"],
        )
        return write_page(
            out, page, args.out, "wrote the cash months", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "receipts_cents": month.receipts_cents,
                    "refunds_cents": month.refunds_cents,
                    "net_cents": month.net_cents,
                    "held_cents": month.held_cents,
                }
                for month in months
            ],
        )
    if not months:
        out.write("no money moved in this period\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "IN", "OUT", "NET", "HELD"),
            [
                (
                    month.month_start.isoformat()[:7],
                    money(month.receipts_cents),
                    money(month.refunds_cents),
                    money(month.net_cents),
                    money(month.held_cents),
                )
                for month in months
            ],
        )
        + "\n"
    )
    out.write(
        f"net for the period {money(sum(month.net_cents for month in months))}, "
        f"held {money(sum(month.held_cents for month in months))}\n"
    )
    return int(ExitStatus.OK)
