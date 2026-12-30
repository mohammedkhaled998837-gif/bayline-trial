"""The invoice list cut three ways: per carrier, per month, per quarter.

The same rows the plain list prints, grouped by the question being asked: who owes what,
what a month billed, what a quarter billed.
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
    non_negative_int,
    repositories,
    table,
    utc_now,
    write_json,
    write_page,
)
from bayline.domain.documents_position_rollups import (
    render_invoice_carriers,
    render_invoice_months,
)
from bayline.services.exchange_export_cuts import (
    export_invoice_carriers,
)
from bayline.services.exchange_export_position import (
    export_invoice_months,
)
from bayline.services.invoicing_cuts import (
    invoice_carriers_report,
    invoice_months_report,
    invoice_quarters_report,
)


def list_cut(context: Context, args: argparse.Namespace, out: TextIO) -> int | None:
    """Hand the roll-up cuts off to their own readers, or answer None for the plain list.

    The three cuts answer different questions - who owes, what each month billed - so each has
    its own reader; the plain list is what is left when none of them was asked for.
    """

    trends = [args.by_month, args.by_quarter]
    if args.by_carrier and any(trends):
        raise ValidationError("give --by-carrier or --by-month, not both")
    if sum(1 for trend in trends if trend) > 1:
        raise ValidationError("give --by-month or --by-quarter, not both")
    if args.by_carrier:
        return _list_by_carrier(context, args, out)
    if args.by_quarter:
        return _list_by_quarter(context, args, out)
    if args.by_month:
        return _list_by_month(context, args, out)
    return None


def _list_by_carrier(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What each carrier was billed at the site, and what it still owes."""
    reports_shared.one_output(args)

    as_of = local_instant(context, args.as_of) if args.as_of else utc_now()
    carriers = invoice_carriers_report(
        context.database, args.facility_id, as_of=as_of, carrier_id=args.carrier_id
    )
    if args.out is not None:
        page = render_invoice_carriers(
            carriers,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
        )
        return write_page(
            out, page, args.out, "wrote the billing roll-up", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_invoice_carriers(carriers),
            args.export_path,
            "wrote the billing roll-up",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": carrier.carrier_id,
                    "name": carrier.name,
                    "invoice_count": carrier.invoice_count,
                    "billed_cents": carrier.billed_cents,
                    "outstanding_cents": carrier.outstanding_cents,
                    "settled_cents": carrier.settled_cents,
                }
                for carrier in carriers
            ],
        )
    if not carriers:
        out.write("nothing has been billed here\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "BILLS", "BILLED", "STILL OWED", "SETTLED"),
            [
                (
                    carrier.name,
                    str(carrier.invoice_count),
                    money(carrier.billed_cents),
                    money(carrier.outstanding_cents),
                    money(carrier.settled_cents),
                )
                for carrier in carriers
            ],
        )
        + "\n"
    )
    out.write(f"still owed {money(sum(carrier.outstanding_cents for carrier in carriers))}\n")
    return int(ExitStatus.OK)


def _list_by_month(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What the site billed month by month, and what of it is still owed."""
    reports_shared.one_output(args)

    as_of = local_instant(context, args.as_of) if args.as_of else utc_now()
    months = invoice_months_report(
        context.database,
        args.facility_id,
        as_of=as_of,
        months=non_negative_int(args.months),
        carrier_id=args.carrier_id,
        status=args.status,
    )
    if args.out is not None:
        page = render_invoice_months(
            months,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
        )
        return write_page(
            out, page, args.out, "wrote the billing trend", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_invoice_months(months),
            args.export_path,
            "wrote the billing trend",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "invoice_count": month.invoice_count,
                    "billed_cents": month.billed_cents,
                    "outstanding_cents": month.outstanding_cents,
                    "settled_cents": month.settled_cents,
                }
                for month in months
            ],
        )
    out.write(
        table(
            ("MONTH", "INVOICES", "BILLED", "STILL OWED", "SETTLED"),
            [
                (
                    month.month_start.isoformat()[:7],
                    str(month.invoice_count),
                    money(month.billed_cents),
                    money(month.outstanding_cents),
                    money(month.settled_cents),
                )
                for month in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _list_by_quarter(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What the site billed quarter by quarter, and what of it is still owed."""
    reports_shared.one_output(args)

    if args.out is not None:
        raise ValidationError("--by-quarter: the quarter trend is a table or CSV, not a page")
    as_of = local_instant(context, args.as_of) if args.as_of else utc_now()
    quarters = invoice_quarters_report(
        context.database,
        args.facility_id,
        as_of=as_of,
        quarters=non_negative_int(args.quarters),
        carrier_id=args.carrier_id,
        status=args.status,
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_invoice_months(quarters),
            args.export_path,
            "wrote the billing trend",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "quarter_start": quarter.month_start.isoformat(),
                    "invoice_count": quarter.invoice_count,
                    "billed_cents": quarter.billed_cents,
                    "outstanding_cents": quarter.outstanding_cents,
                    "settled_cents": quarter.settled_cents,
                }
                for quarter in quarters
            ],
        )
    out.write(
        table(
            ("QUARTER", "INVOICES", "BILLED", "STILL OWED", "SETTLED"),
            [
                (
                    quarter.month_start.isoformat(),
                    str(quarter.invoice_count),
                    money(quarter.billed_cents),
                    money(quarter.outstanding_cents),
                    money(quarter.settled_cents),
                )
                for quarter in quarters
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)
