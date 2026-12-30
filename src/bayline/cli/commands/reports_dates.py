"""The money reports that turn on a date: what falls due, and what is overdue.

A due date is the axis these two share - one looks forward from it, the other back -
so they sit together, away from the reports about periods and about accounts.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    moment,
    money,
    non_negative_int,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.domain.documents_ledger import render_due, render_late
from bayline.domain.documents_position_dues import (
    render_due_carriers,
    render_due_forecast,
    render_late_months,
)
from bayline.domain.finance import LateCharge, late_by_month
from bayline.domain.reports_money_due import (
    DueCarrier,
    DueRow,
    due_by_carrier,
    due_by_month,
)
from bayline.services.exchange_export_advice import export_due
from bayline.services.exchange_export_cuts import export_due_carriers
from bayline.services.exchange_export_position import export_late, export_late_months
from bayline.services.reports import due_report, late_report


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the due and late reports to the ``report`` group."""

    late = actions.add_parser("late", help="what is overdue, and what a late charge would be")
    late.add_argument("--facility", required=True, dest="facility_id")
    late.add_argument("--as-of", required=True, dest="as_of")
    late.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    late.add_argument("--grace", default="0", help="days to allow before calling it late")
    late.add_argument(
        "--rate-bps",
        default="0",
        dest="rate_bps",
        help="annual rate in basis points, 10000 = 100 percent",
    )
    late.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="group the late money by the month the bills fell due in",
    )
    late.add_argument(
        "--export", default=None, dest="export_path", help="write the late report as CSV"
    )
    late.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    late.add_argument("--out", default=None, help="write the late report as a page")
    late.set_defaults(handler=_late)

    due = actions.add_parser("due", help="what falls due in the next few days")
    due.add_argument("--facility", required=True, dest="facility_id")
    due.add_argument("--as-of", required=True, dest="as_of")
    due.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    due.add_argument(
        "--within",
        default="14",
        help="how many days ahead to look, 0 is today alone",
    )
    due.add_argument(
        "--by-carrier", action="store_true", dest="by_carrier", help="roll the list up per carrier"
    )
    due.add_argument(
        "--by-month", action="store_true", dest="by_month", help="forecast it month by month"
    )
    due.add_argument("--export", default=None, dest="export_path", help="write the due list as CSV")
    due.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    due.add_argument("--out", default=None, help="write the calling sheet as a page")
    due.set_defaults(handler=_due)


def _due(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    as_of = local_instant(context, args.as_of)
    within_days = non_negative_int(args.within)
    rows = due_report(
        context.database,
        args.facility_id,
        as_of=as_of,
        within_days=within_days,
        carrier_id=args.carrier_id,
    )
    reports_shared.one_cut(args, "--by-carrier", "--by-month")
    if args.by_month:
        return _due_months(context, out, args=args, rows=rows, as_of=as_of, within_days=within_days)
    if args.out is not None or args.export_path is not None:
        return _due_page(context, out, args, rows=rows, as_of=as_of, within_days=within_days)
    if args.by_carrier:
        return _due_rollup(context, out, rows=rows, within_days=within_days)
    if context.as_json:
        return write_json(out, [_due_payload(row) for row in rows])
    if not rows:
        out.write(f"nothing falls due in the next {within_days} days\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "INVOICE", "DUE", "DAYS", "STILL OWED"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    row.number,
                    moment(row.due_at, context.zone),
                    str(row.days_until),
                    money(row.outstanding_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(f"due in the window {money(sum(row.outstanding_cents for row in rows))}\n")
    return int(ExitStatus.OK)


def _due_page(
    context: Context,
    out: TextIO,
    args: argparse.Namespace,
    *,
    rows: list[DueRow],
    as_of: datetime,
    within_days: int,
) -> int:
    """Write the due list, or the per-carrier roll-up of it, as the page a site sends.

    The two pages answer different questions - one is the list, the other is the round of
    calls - so the roll-up is chosen first, the same order the table path takes.
    """
    reports_shared.one_output(args)

    facility = repositories.facilities.get(context.database, args.facility_id)
    if args.export_path is not None:
        if args.by_carrier:
            return write_page(
                out,
                export_due_carriers(due_by_carrier(rows=rows)),
                args.export_path,
                "wrote the due calling sheet",
                force=getattr(args, "force", False),
            )
        return write_page(
            out,
            export_due(
                context.database,
                args.facility_id,
                as_of=as_of,
                within_days=within_days,
                carrier_id=args.carrier_id,
            ),
            args.export_path,
            "wrote the due list",
            force=getattr(args, "force", False),
        )
    if args.by_carrier:
        page = render_due_carriers(
            due_by_carrier(rows=rows),
            facility=facility,
            as_of=as_of,
            within_days=within_days,
            names={
                carrier.id: carrier.name
                for carrier in repositories.carriers.list_all(context.database)
            },
        )
        return write_page(
            out, page, args.out, "wrote the due calling sheet", force=getattr(args, "force", False)
        )
    page = render_due(rows, facility=facility, as_of=as_of, within_days=within_days)
    return write_page(
        out, page, args.out, "wrote the due list", force=getattr(args, "force", False)
    )


def _due_months(
    context: Context,
    out: TextIO,
    *,
    args: argparse.Namespace,
    rows: list[DueRow],
    as_of: datetime,
    within_days: int,
) -> int:
    """What falls due, gathered by the month it falls due in, as a forecast."""

    months = due_by_month(rows=rows, zone=context.zone)
    if args.out is not None:
        page = render_due_forecast(
            months,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
            within_days=within_days,
        )
        return write_page(
            out, page, args.out, "wrote the due forecast", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "invoices": month.invoices,
                    "due_cents": month.due_cents,
                }
                for month in months
            ],
        )
    if not months:
        out.write("nothing falls due in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "INVOICES", "DUE"),
            [
                (month.month_start.isoformat()[:7], str(month.invoices), money(month.due_cents))
                for month in months
            ],
        )
        + "\n"
    )
    out.write(f"forecast in the window {money(sum(month.due_cents for month in months))}\n")
    return int(ExitStatus.OK)


def _due_payload(row: DueRow) -> dict[str, object]:
    """One invoice on the due list as JSON, with its date rather than a countdown."""

    return {
        "invoice_id": row.invoice_id,
        "number": row.number,
        "carrier_id": row.carrier_id,
        "due_at": row.due_at.isoformat(),
        "days_until": row.days_until,
        "outstanding_cents": row.outstanding_cents,
    }


def _due_rollup(context: Context, out: TextIO, *, rows: list[DueRow], within_days: int) -> int:
    """The due list per carrier: how many bills, how much, and how soon the first is due."""

    rolled = due_by_carrier(rows=rows)
    if context.as_json:
        return write_json(out, [_due_carrier_payload(row) for row in rolled])
    if not rolled:
        out.write(f"nothing falls due in the next {within_days} days\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "INVOICES", "DUE IN", "STILL OWED"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    str(row.invoices),
                    f"{row.soonest_days_until}d",
                    money(row.total_cents),
                )
                for row in rolled
            ],
        )
        + "\n"
    )
    out.write(f"due in the window {money(sum(row.total_cents for row in rolled))}\n")
    return int(ExitStatus.OK)


def _due_carrier_payload(row: DueCarrier) -> dict[str, object]:
    """One carrier's share of the due list as JSON."""

    return {
        "carrier_id": row.carrier_id,
        "invoices": row.invoices,
        "total_cents": row.total_cents,
        "soonest_days_until": row.soonest_days_until,
    }


def _late(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    rows = late_report(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        grace_days=non_negative_int(args.grace),
        annual_basis_points=non_negative_int(args.rate_bps),
        carrier_id=args.carrier_id,
    )
    if args.by_month:
        return _late_months(
            context, out, args=args, rows=rows, as_of=local_instant(context, args.as_of)
        )
    if args.out is not None:
        page = render_late(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=local_instant(context, args.as_of),
            grace_days=non_negative_int(args.grace),
            rate_text=reports_shared.percent_text(non_negative_int(args.rate_bps)),
        )
        return write_page(
            out, page, args.out, "wrote the late report", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_late(rows),
            args.export_path,
            "wrote the late report",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(out, [_late_payload(row) for row in rows])
    if not rows:
        out.write("nothing is late\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "INVOICES", "DAYS LATE", "OVERDUE", "CHARGE"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    str(len(row.invoices)),
                    str(row.days_late),
                    money(row.outstanding_cents),
                    money(row.charge_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(
        f"overdue {money(sum(row.outstanding_cents for row in rows))}, "
        f"charge {money(sum(row.charge_cents for row in rows))}\n"
    )
    return int(ExitStatus.OK)


def _late_months(
    context: Context,
    out: TextIO,
    *,
    args: argparse.Namespace,
    rows: list[LateCharge],
    as_of: datetime,
) -> int:
    """What is late, gathered by the month each bill fell due in."""
    reports_shared.one_output(args)

    months = late_by_month(rows=rows, zone=context.zone)
    if args.out is not None:
        page = render_late_months(
            months,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
            rate_text=reports_shared.percent_text(non_negative_int(args.rate_bps)),
        )
        return write_page(
            out, page, args.out, "wrote the late months", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_late_months(months),
            args.export_path,
            "wrote the late months",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "invoices": month.invoices,
                    "outstanding_cents": month.outstanding_cents,
                    "charge_cents": month.charge_cents,
                }
                for month in months
            ],
        )
    if not months:
        out.write("nothing is late\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "INVOICES", "OVERDUE", "CHARGE"),
            [
                (
                    month.month_start.isoformat()[:7],
                    str(month.invoices),
                    money(month.outstanding_cents),
                    money(month.charge_cents),
                )
                for month in months
            ],
        )
        + "\n"
    )
    out.write(f"overdue in the window {money(sum(month.outstanding_cents for month in months))}\n")
    return int(ExitStatus.OK)


def _late_payload(row: LateCharge) -> dict[str, object]:
    """One carrier's late money as JSON, with each invoice behind the total."""

    return {
        "carrier_id": row.carrier_id,
        "invoices": len(row.invoices),
        "days_late": row.days_late,
        "outstanding_cents": row.outstanding_cents,
        "charge_cents": row.charge_cents,
        "detail": [
            {
                "invoice_id": invoice.invoice_id,
                "number": invoice.number,
                "due_at": invoice.due_at.isoformat(),
                "days_late": invoice.days_late,
                "outstanding_cents": invoice.outstanding_cents,
                "charge_cents": invoice.charge_cents,
            }
            for invoice in row.invoices
        ],
    }
