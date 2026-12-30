"""Reading invoices back: the list, its heading and one invoice's history.

The list and the history read the same rows the invoice pages print, and both need the last
instant of a day an operator named, so they live together here and the writing commands stay
in `invoices.py`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta
from typing import TextIO
from zoneinfo import ZoneInfo

from bayline.cli.commands import invoice_views, invoices_cuts, reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    day_text,
    moment,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.parsing import local_day
from bayline.domain.documents import render_history
from bayline.domain.documents_lists import (
    invoice_list_line,
    render_invoice_list,
)
from bayline.services.exchange_export import export_invoice_list
from bayline.services.exchange_export_trails import export_invoice_history
from bayline.services.invoice_history import history_for_invoice
from bayline.services.invoicing import list_invoices


def _end_of_day(context: Context, text: str) -> datetime:
    """The last instant of the day an operator named, so a due date on it counts.

    ``--due-before`` reads as a day in ordinary speech: "due by Friday" includes a bill
    due on Friday. Turning the day into its last instant keeps that reading and leaves
    the comparison itself plain.
    """

    day = local_day(text)
    start = datetime.combine(day, time.min, tzinfo=ZoneInfo(context.zone))
    return start + timedelta(days=1) - timedelta(microseconds=1)


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    cut = invoices_cuts.list_cut(context, args, out)
    if cut is not None:
        return cut
    invoices = list_invoices(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        status=args.status,
        due_after=_end_of_day(context, args.due_after) if args.due_after else None,
        due_before=_end_of_day(context, args.due_before) if args.due_before else None,
    )
    balances = [
        invoice_views.balance(database=context.database, invoice=invoice) for invoice in invoices
    ]
    rows = [
        invoice_list_line(invoice, outstanding_cents=found.outstanding_cents)
        for invoice, found in zip(invoices, balances, strict=True)
    ]
    if args.export_path is not None:
        return write_page(
            out,
            export_invoice_list(
                context.database,
                args.facility_id,
                carrier_id=args.carrier_id,
                status=args.status,
                due_after=_end_of_day(context, args.due_after) if args.due_after else None,
                due_before=_end_of_day(context, args.due_before) if args.due_before else None,
            ),
            args.export_path,
            "wrote the invoice list",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_invoice_list(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            title=_list_title(context, args),
            zone=context.zone,
        )
        return write_page(
            out, page, args.out, "wrote the invoice list", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            [
                invoice_views.payload(invoice, figures=found)
                for invoice, found in zip(invoices, balances, strict=True)
            ],
        )
    out.write(
        table(
            ("NUMBER", "FROM", "TO", "STATUS", "TOTAL", "BALANCE", "LINES"),
            [
                (
                    row.number,
                    day_text(row.period_start, context.zone),
                    day_text(row.period_end, context.zone),
                    row.status,
                    money(row.total_cents),
                    money(row.outstanding_cents),
                    str(row.lines),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _list_title(context: Context, args: argparse.Namespace) -> str:
    """What the list was filtered to, said the way the sheet can print it."""

    parts: list[str] = []
    if args.carrier_id is not None:
        parts.append(repositories.carriers.get(context.database, args.carrier_id).name)
    if args.status is not None:
        parts.append(args.status)
    if args.due_after is not None or args.due_before is not None:
        parts.append(f"due {args.due_after or 'any time'} to {args.due_before or 'any time'}")
    return ", ".join(parts) if parts else "every invoice at this site"


def _history(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    if args.export_path is not None:
        return write_page(
            out,
            export_invoice_history(context.database, args.invoice_id),
            args.export_path,
            "wrote the history",
            force=getattr(args, "force", False),
        )
    entries = history_for_invoice(context.database, args.invoice_id)
    if args.out is not None:
        invoice = repositories.invoices.get(context.database, args.invoice_id)
        page = render_history(
            entries,
            invoice=invoice,
            facility=repositories.facilities.get(context.database, invoice.facility_id),
            carrier=repositories.carriers.get(context.database, invoice.carrier_id),
        )
        return write_page(
            out, page, args.out, "wrote the history", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "occurred_at": entry.occurred_at.isoformat(),
                    "kind": entry.kind,
                    "reference": entry.reference,
                    "amount_cents": entry.amount_cents,
                    "balance_cents": entry.balance_cents,
                }
                for entry in entries
            ],
        )
    out.write(
        table(
            ("WHEN", "KIND", "REFERENCE", "AMOUNT", "BALANCE"),
            [
                (
                    moment(entry.occurred_at, context.zone),
                    entry.kind,
                    entry.reference,
                    money(entry.amount_cents),
                    money(entry.balance_cents),
                )
                for entry in entries
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)
