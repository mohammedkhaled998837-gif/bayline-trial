"""The commands that answer whose money the site is holding.

`payment unapplied` lists the receipts no invoice was charged with; the same command cut by
carrier answers the question a bookkeeper closes a month with. Both live here so the list and
the roll-up sit beside each other and read the same receipts.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    moment,
    money,
    repositories,
    table,
    utc_now,
    write_json,
    write_page,
)
from bayline.cli.commands.payment_views import arrival
from bayline.domain.documents_position import render_held_by_carrier, render_held_by_month
from bayline.services.exchange_export_held import (
    export_unapplied,
)
from bayline.services.exchange_export_position import (
    export_held_by_carrier,
    export_held_by_month,
)
from bayline.services.payments_receipts import (
    held_by_carrier,
    held_by_month,
    unapplied_receipts,
)


def register_unapplied(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the unapplied receipt commands to the ``payment`` group."""

    unapplied = actions.add_parser("unapplied", help="receipts still holding money no invoice paid")
    unapplied.add_argument("--carrier", dest="carrier_id", help="only this carrier's receipts")
    unapplied.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="roll the held money up by the month it arrived",
    )
    unapplied.add_argument(
        "--by-carrier",
        action="store_true",
        dest="by_carrier",
        help="roll the held money up per carrier",
    )
    unapplied.add_argument(
        "--out", default=None, help="write the roll-up, by carrier or by month, as a page"
    )
    unapplied.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    unapplied.add_argument(
        "--as-of", default=None, dest="as_of", help="count the ages to this day, not today"
    )
    unapplied.add_argument("--facility", dest="facility_id", help="only this site's receipts")
    unapplied.add_argument(
        "--export", default=None, dest="export_path", help="write the list as CSV"
    )
    unapplied.set_defaults(handler=_unapplied_command)


def _held_by_carrier(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    as_of = arrival(context, args.as_of)
    if args.out is not None:
        if args.facility_id is None:
            raise ValidationError("give --facility with --out, so the page names the site")
        page = render_held_by_carrier(
            held_by_carrier(
                context.database,
                facility_id=args.facility_id,
                carrier_id=args.carrier_id,
                as_of=as_of,
            ),
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of or utc_now(),
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the money held on account",
            force=getattr(args, "force", False),
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_held_by_carrier(
                context.database,
                facility_id=args.facility_id,
                carrier_id=args.carrier_id,
                as_of=as_of,
            ),
            args.export_path,
            "wrote the money held on account",
            force=getattr(args, "force", False),
        )
    carriers = held_by_carrier(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        as_of=as_of,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "carriers": [
                    {
                        "carrier_id": row.carrier_id,
                        "name": row.name,
                        "receipt_count": row.receipt_count,
                        "held_cents": row.held_cents,
                        "oldest_held_on": row.oldest_held_on.isoformat(),
                        "oldest_days": row.oldest_days,
                    }
                    for row in carriers
                ],
                "total_cents": sum(row.held_cents for row in carriers),
            },
        )
    if not carriers:
        out.write("no carrier is holding money here\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "RECEIPTS", "HELD", "OLDEST", "DAYS"),
            [
                (
                    row.name,
                    str(row.receipt_count),
                    money(row.held_cents),
                    row.oldest_held_on.isoformat(),
                    str(row.oldest_days),
                )
                for row in carriers
            ],
        )
        + "\n"
    )
    out.write(f"total held {money(sum(row.held_cents for row in carriers))}\n")
    return int(ExitStatus.OK)


def _held_by_month(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The held money cut by the month it arrived, as a table or as JSON."""
    reports_shared.one_output(args)

    as_of = arrival(context, args.as_of)
    if args.out is not None:
        if args.facility_id is None:
            raise ValidationError("give --facility with --out, so the page names the site")
        page = render_held_by_month(
            held_by_month(
                context.database,
                facility_id=args.facility_id,
                carrier_id=args.carrier_id,
                as_of=as_of,
            ),
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of or utc_now(),
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the money held on account",
            force=getattr(args, "force", False),
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_held_by_month(
                context.database,
                facility_id=args.facility_id,
                carrier_id=args.carrier_id,
                as_of=as_of,
            ),
            args.export_path,
            "wrote the money held on account",
            force=getattr(args, "force", False),
        )
    months = held_by_month(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        as_of=as_of,
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "receipt_count": month.receipt_count,
                    "held_cents": month.held_cents,
                    "oldest_days": month.oldest_days,
                }
                for month in months
            ],
        )
    if not months:
        out.write("no carrier is holding money here\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "RECEIPTS", "HELD", "OLDEST"),
            [
                (
                    month.month_start.isoformat()[:7],
                    str(month.receipt_count),
                    money(month.held_cents),
                    f"{month.oldest_days}d",
                )
                for month in months
            ],
        )
        + "\n"
    )
    out.write(f"total held {money(sum(month.held_cents for month in months))}\n")
    return int(ExitStatus.OK)


def _unapplied_command(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_cut(args, "--by-carrier", "--by-month")
    if args.by_month:
        return _held_by_month(context, args, out)
    if args.by_carrier:
        return _held_by_carrier(context, args, out)
    if args.export_path is not None:
        return write_page(
            out,
            export_unapplied(
                context.database, carrier_id=args.carrier_id, facility_id=args.facility_id
            ),
            args.export_path,
            "wrote the unapplied receipts",
            force=getattr(args, "force", False),
        )
    holding = unapplied_receipts(
        context.database, carrier_id=args.carrier_id, facility_id=args.facility_id
    )
    total = sum(left for _, left in holding)
    if context.as_json:
        return write_json(
            out,
            {
                "receipts": [
                    {
                        "id": receipt.id,
                        "carrier_id": receipt.carrier_id,
                        "invoice_id": receipt.invoice_id,
                        "reference": receipt.reference,
                        "received_at": moment(receipt.received_at, context.zone),
                        "amount_cents": receipt.amount_cents,
                        "unallocated_cents": left,
                    }
                    for receipt, left in holding
                ],
                "total_cents": total,
            },
        )
    if not holding:
        out.write("every receipt is fully applied\n")
        return int(ExitStatus.OK)
    rows = [
        [
            moment(receipt.received_at, context.zone),
            repositories.carriers.get(context.database, receipt.carrier_id).name,
            receipt.reference or "-",
            money(receipt.amount_cents),
            money(left),
        ]
        for receipt, left in holding
    ]
    out.write(table(["RECEIVED", "CARRIER", "REFERENCE", "AMOUNT", "LEFT"], rows) + "\n")
    out.write(f"{len(holding)} receipt(s) holding {money(total)}\n")
    return int(ExitStatus.OK)
