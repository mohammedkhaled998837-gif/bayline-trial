"""The refunds report: money sent back, per carrier or week by week.

Refunds are money leaving the site, so the report that answers for them sits on its own,
away from the reports about money arriving and money still owed.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import add_window, render_rows, window
from bayline.domain.documents_ledger import render_refunds
from bayline.domain.documents_position_dues import render_refund_months
from bayline.domain.reports_money_refunds import (
    RefundMonth,
    RefundSummary,
    RefundWeek,
)
from bayline.services.reports_refunds import (
    refund_lines,
    refund_months_report,
    refund_quarters_report,
    refund_report,
    refund_weeks_report,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the refunds report to the ``report`` group."""

    refunds = actions.add_parser("refunds", help="money sent back to carriers in a period")
    add_window(refunds)
    refunds.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    refunds.add_argument(
        "--by-week", action="store_true", dest="by_week", help="group the period into weeks"
    )
    refunds.add_argument(
        "--by-month", action="store_true", dest="by_month", help="group the period into months"
    )
    refunds.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="group the period into calendar quarters",
    )
    refunds.add_argument(
        "--out", default=None, help="write the refunds as a page instead of a table"
    )
    refunds.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    refunds.set_defaults(handler=_refunds)


def _refunds(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    cuts = [args.by_week, args.by_month, args.by_quarter]
    if sum(1 for cut in cuts if cut) > 1:
        raise ValidationError("give one of --by-week, --by-month or --by-quarter, not both")
    if args.by_week or args.by_month or args.by_quarter:
        return _refunds_cut(context, args, out)
    rows = refund_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **window(context, args),
    )
    if args.out is not None:
        page = render_refunds(
            rows,
            refund_lines(
                context.database,
                args.facility_id,
                carrier_id=args.carrier_id,
                **window(context, args),
            ),
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=local_instant(context, args.start),
            end=local_instant(context, args.end),
        )
        return write_page(
            out, page, args.out, "wrote the refunds", force=getattr(args, "force", False)
        )
    return render_rows(
        context,
        out,
        rows,
        _refund_payload,
        ("CARRIER", "REFUNDS", "TOTAL", "FROM ACCOUNT"),
        cells=lambda row: (
            reports_shared.carrier_code(context, row.carrier_id),
            str(row.refunds),
            money(row.total_cents),
            money(row.on_account_cents),
        ),
    )


def _refunds_cut(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Money sent back in the period, cut into weeks or months."""

    span = window(context, args)
    rows: list[RefundWeek] | list[RefundMonth]
    if args.by_quarter:
        rows = refund_quarters_report(
            context.database, args.facility_id, carrier_id=args.carrier_id, **span
        )
        heading, key = "QUARTER", "quarter_start"
    elif args.by_month:
        rows = refund_months_report(
            context.database, args.facility_id, carrier_id=args.carrier_id, **span
        )
        heading, key = "MONTH", "month_start"
    else:
        rows = refund_weeks_report(
            context.database, args.facility_id, carrier_id=args.carrier_id, **span
        )
        heading, key = "WEEK OF", "week_start"
    if args.out is not None:
        if not args.by_month:
            raise ValidationError("--out writes the month page; give --by-month with it")
        page = render_refund_months(
            rows,  # type: ignore[arg-type]
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=span["start"],
            end=span["end"],
        )
        return write_page(
            out, page, args.out, "wrote the refund months", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    key: row.period_start.isoformat(),
                    "refunds": row.refunds,
                    "total_cents": row.total_cents,
                    "on_account_cents": row.on_account_cents,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("nothing went back in this period\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            (heading, "REFUNDS", "TOTAL", "FROM ACCOUNT"),
            [
                (
                    row.period_start.isoformat(),
                    str(row.refunds),
                    money(row.total_cents),
                    money(row.on_account_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(f"sent back in the period {money(sum(row.total_cents for row in rows))}\n")
    return int(ExitStatus.OK)


def _refund_payload(row: RefundSummary) -> dict[str, object]:
    """One carrier's refunds as JSON, with the part that came out of money on account."""

    return {
        "carrier_id": row.carrier_id,
        "refunds": row.refunds,
        "total_cents": row.total_cents,
        "on_account_cents": row.on_account_cents,
    }
