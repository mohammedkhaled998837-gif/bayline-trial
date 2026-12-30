"""Reading credit notes back: the list, one invoice's notes, and the JSON shape.

The list and the per-invoice view read the same notes through `credits_reports`, so they sit
together here and the commands that raise and reverse a note stay in `credits.py`.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import credits_cuts, reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    moment,
    money,
    repositories,
    table,
    write_page,
)
from bayline.cli.render import dump
from bayline.domain.credits import CreditNote
from bayline.domain.documents_lists import (
    CreditNoteLine,
    render_credit_notes,
    render_invoice_credits,
)
from bayline.services.billing import outstanding_for
from bayline.services.credits import (
    credits_for_invoice,
)
from bayline.services.credits_reports import (
    list_credits,
)
from bayline.services.exchange_export_money import (
    export_credits,
)


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    reports_shared.one_cut(args, "--by-carrier", "--by-month")
    if args.reversed_only and (args.by_carrier or args.by_month):
        raise ValidationError("give --reversed with the plain list, not a roll-up")
    if args.by_carrier:
        return credits_cuts.list_by_carrier(context, args, out)
    if args.by_month:
        return credits_cuts.list_by_month(context, args, out)
    if args.export_path is not None:
        return write_page(
            out,
            export_credits(
                context.database,
                args.facility_id,
                **credits_cuts.window_of(context, args),
            ),
            args.export_path,
            "wrote the credit notes",
            force=getattr(args, "force", False),
        )
    notes = list_credits(
        context.database,
        args.facility_id,
        reversed_only=args.reversed_only,
        **credits_cuts.window_of(context, args),
    )
    if args.out is not None:
        page = render_credit_notes(
            [
                CreditNoteLine(
                    number=note.number,
                    raised_on=moment(note.created_at, context.zone),
                    amount_cents=note.amount_cents,
                    tax_cents=note.tax_cents,
                    reason=note.reason,
                    invoice_number=repositories.invoices.get(
                        context.database, note.invoice_id
                    ).number,
                    reversed_on=(
                        None if note.reversed_at is None else moment(note.reversed_at, context.zone)
                    ),
                )
                for note in notes
            ],
            facility=repositories.facilities.get(context.database, args.facility_id),
            title=credits_cuts.list_title(context, args),
        )
        return write_page(
            out, page, args.out, "wrote the credit notes", force=getattr(args, "force", False)
        )
    return _rows(context, out, notes, "no credit notes at this facility")


def _for_invoice(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    notes = credits_for_invoice(context.database, args.invoice_id)
    if args.out is not None:
        invoice = repositories.invoices.get(context.database, args.invoice_id)
        page = render_invoice_credits(
            [_note_line(context, note) for note in notes],
            invoice=invoice,
            carrier_name=repositories.carriers.get(context.database, invoice.carrier_id).name,
            facility=repositories.facilities.get(context.database, invoice.facility_id),
            owed_cents=outstanding_for(context.database, invoice),
            zone=context.zone,
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the credits against the invoice",
            force=getattr(args, "force", False),
        )
    return _rows(context, out, notes, "no credit notes against this invoice")


def _note_line(context: Context, note: CreditNote) -> CreditNoteLine:
    """One note as the line the sheets print: the number, the day and the bill it reduced."""

    return CreditNoteLine(
        number=note.number,
        raised_on=moment(note.created_at, context.zone),
        amount_cents=note.amount_cents,
        tax_cents=note.tax_cents,
        reason=note.reason,
        invoice_number=repositories.invoices.get(context.database, note.invoice_id).number,
        reversed_on=None if note.reversed_at is None else moment(note.reversed_at, context.zone),
    )


def _rows(context: Context, out: TextIO, notes: list[CreditNote], empty: str) -> int:
    """Write the notes as JSON for scripts, a table for people, or the empty line."""

    if context.as_json:
        body = dump([payload(note) for note in notes])
    elif not notes:
        body = empty
    else:
        body = table(
            ("NUMBER", "RAISED", "AMOUNT", "REASON", "INVOICE", "REVERSED"),
            [
                (
                    note.number,
                    moment(note.created_at, context.zone),
                    money(note.amount_cents),
                    note.reason,
                    repositories.invoices.get(context.database, note.invoice_id).number,
                    "-" if note.reversed_at is None else moment(note.reversed_at, context.zone),
                )
                for note in notes
            ],
        )
    out.write(body + "\n")
    return int(ExitStatus.OK)


def payload(note: CreditNote) -> dict[str, object]:
    """The JSON shape of a credit note."""

    return {
        "id": note.id,
        "number": note.number,
        "invoice_id": note.invoice_id,
        "carrier_id": note.carrier_id,
        "amount_cents": note.amount_cents,
        "net_cents": note.net_cents,
        "tax_cents": note.tax_cents,
        "reason": note.reason,
        "created_at": note.created_at.isoformat(),
        "reversed_at": None if note.reversed_at is None else note.reversed_at.isoformat(),
    }
