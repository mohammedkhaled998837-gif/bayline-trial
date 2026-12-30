"""The open-dispute screens: what is pending, cut by carrier, by month or by site.

The pending table, its page, its JSON and its two cuts all read the same open rows, so they
live together here and the writes that open and settle a dispute stay in the command module.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    moment,
    money,
    repositories,
    table,
    utc_now,
    write_json,
    write_page,
)
from bayline.domain.disputes import Dispute
from bayline.domain.documents_lists import (
    DisputeLine,
    render_disputes_by_carrier,
    render_disputes_by_month,
    render_open_disputes,
)
from bayline.services.disputes import list_open_disputes
from bayline.services.disputes_rollups import (
    OpenDispute,
    disputes_by_carrier,
    disputes_by_month,
    open_disputes,
)
from bayline.services.exchange_export_cuts import export_disputes_by_month
from bayline.services.exchange_export_disputes import export_open_disputes
from bayline.services.exchange_export_rollups import export_disputes_by_carrier


def _pending(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.out is not None and args.export_path is not None:
        raise ValidationError("give --out or --export, not both")
    if args.out is None and args.export_path is None and not (args.by_carrier or args.by_month):
        disputes = list_open_disputes(
            context.database, carrier_id=args.carrier_id, facility_id=args.facility_id
        )
        return _rows(context, out, disputes)
    as_of = None if args.as_of is None else local_instant(context, args.as_of)
    rows = open_disputes(
        context.database,
        carrier_id=args.carrier_id,
        facility_id=args.facility_id,
        as_of=as_of,
    )
    rolled = _pending_cut(context, args, out, rows=rows, as_of=as_of or utc_now())
    if rolled is not None:
        return rolled
    if args.export_path is not None:
        return write_page(
            out,
            export_open_disputes(rows),
            args.export_path,
            "wrote the open disputes",
            force=getattr(args, "force", False),
        )
    page = render_open_disputes(
        [
            DisputeLine(
                invoice_number=row.invoice_number,
                carrier_name=row.carrier_name,
                opened_on=moment(row.dispute.opened_at, context.zone),
                days_open=row.days_open,
                contested_cents=row.contested_cents,
                reason=row.dispute.reason,
            )
            for row in rows
        ],
        heading=_pending_heading(context, args),
        title=_pending_title(context, args),
        as_of=as_of or utc_now(),
        zone=context.zone,
    )
    return write_page(
        out, page, args.out, "wrote the open disputes", force=getattr(args, "force", False)
    )


def _pending_cut(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    rows: list[OpenDispute],
    as_of: datetime,
) -> int | None:
    """Hand a roll-up cut off to its own reader, or answer None for the one-by-one sheet."""

    reports_shared.one_cut(args, "--by-carrier", "--by-month")
    if args.by_carrier:
        return _pending_by_carrier(context, args, out, rows=rows, as_of=as_of)
    if args.by_month:
        return _pending_by_month(context, args, out, rows=rows, as_of=as_of)
    return None


def _pending_by_carrier(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    rows: list[OpenDispute],
    as_of: datetime,
) -> int:
    """The open objections rolled up per carrier, as a table, a page or CSV."""

    carriers = disputes_by_carrier(rows)
    if args.export_path is not None:
        return write_page(
            out,
            export_disputes_by_carrier(carriers),
            args.export_path,
            "wrote the open disputes per carrier",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_disputes_by_carrier(
            carriers,
            heading=_pending_heading(context, args),
            as_of=as_of,
            zone=context.zone,
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the open disputes per carrier",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": carrier.carrier_id,
                    "name": carrier.name,
                    "open_count": carrier.open_count,
                    "contested_cents": carrier.contested_cents,
                    "oldest_days": carrier.oldest_days,
                }
                for carrier in carriers
            ],
        )
    if not carriers:
        out.write("nothing is being contested\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "OPEN", "CONTESTED", "OLDEST"),
            [
                (
                    carrier.name,
                    str(carrier.open_count),
                    money(carrier.contested_cents),
                    f"{carrier.oldest_days}d",
                )
                for carrier in carriers
            ],
        )
        + "\n"
    )
    out.write(f"contested in all {money(sum(row.contested_cents for row in carriers))}\n")
    return int(ExitStatus.OK)


def _pending_by_month(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    rows: list[OpenDispute],
    as_of: datetime,
) -> int:
    """The open objections rolled up by the month they were raised in."""

    months = disputes_by_month(rows, zone=context.zone)
    if args.export_path is not None:
        return write_page(
            out,
            export_disputes_by_month(months),
            args.export_path,
            "wrote the open disputes by month",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_disputes_by_month(
            months, heading=_pending_heading(context, args), as_of=as_of, zone=context.zone
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the open disputes by month",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "open_count": month.open_count,
                    "contested_cents": month.contested_cents,
                    "oldest_days": month.oldest_days,
                }
                for month in months
            ],
        )
    if not months:
        out.write("nothing is being contested\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "OPEN", "CONTESTED", "OLDEST"),
            [
                (
                    month.month_start.isoformat()[:7],
                    str(month.open_count),
                    money(month.contested_cents),
                    f"{month.oldest_days}d",
                )
                for month in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _pending_heading(context: Context, args: argparse.Namespace) -> str:
    """The site the sheet is about, or that it covers every site."""

    if args.facility_id is None:
        return "every site"
    facility = repositories.facilities.get(context.database, args.facility_id)
    return f"{facility.name} ({facility.code})"


def _pending_title(context: Context, args: argparse.Namespace) -> str:
    """What the list was narrowed to, said the way the sheet can print it."""

    if args.carrier_id is None:
        return "every open objection"
    return repositories.carriers.get(context.database, args.carrier_id).name


def _rows(context: Context, out: TextIO, disputes: list[Dispute]) -> int:
    """Write the disputes as JSON for scripts or as a table for people."""

    if context.as_json:
        return write_json(out, [payload(dispute) for dispute in disputes])
    out.write(_table(context, disputes) + "\n")
    return int(ExitStatus.OK)


def _table(context: Context, disputes: list[Dispute]) -> str:
    """The disputes as a table a person reads: the invoice by its number."""

    rows = [
        (
            dispute.id,
            repositories.invoices.get(context.database, dispute.invoice_id).number,
            dispute.status,
            "-" if dispute.credit_cents is None else money(dispute.credit_cents),
            dispute.reason,
        )
        for dispute in disputes
    ]
    return table(("ID", "INVOICE", "STATUS", "CREDIT", "REASON"), rows)


def payload(dispute: Dispute) -> dict[str, object]:
    """The JSON shape of a dispute."""

    return {
        "id": dispute.id,
        "invoice_id": dispute.invoice_id,
        "invoice_line_id": dispute.invoice_line_id,
        "opened_at": dispute.opened_at.isoformat(),
        "reason": dispute.reason,
        "status": dispute.status,
        "resolved_at": None if dispute.resolved_at is None else dispute.resolved_at.isoformat(),
        "credit_cents": dispute.credit_cents,
        "resolution_note": dispute.resolution_note,
    }
