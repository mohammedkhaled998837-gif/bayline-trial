"""Credit note commands: giving money back on an invoice already issued."""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import TextIO

from bayline.cli.commands.credits_readers import _for_invoice, _list, payload
from bayline.cli.commands.kit import Context, ExitStatus, local_instant, money, write_json
from bayline.cli.render import emit_created
from bayline.services.credits import (
    issue_credit_note,
    plan_credit,
    plan_credit_reversal,
    reverse_credit_note,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``credit`` command group."""

    group = subparsers.add_parser("credit", help="reduce an issued invoice")
    actions = group.add_subparsers(dest="credit_command", metavar="ACTION")

    add = actions.add_parser("add", help="raise a credit note against an issued invoice")
    add.add_argument("--invoice", required=True, dest="invoice_id")
    add.add_argument("--amount", required=True)
    add.add_argument("--reason", required=True)
    add.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what the credit would leave owing, and change nothing",
    )
    add.add_argument(
        "--raised-at",
        default=None,
        dest="raised_at",
        help="the day the note was agreed, when it is not today",
    )
    add.set_defaults(handler=_add)

    reverse = actions.add_parser("reverse", help="take back a credit note raised in error")
    reverse.add_argument("--id", required=True, dest="note_id")
    reverse.add_argument("--reason", required=True)
    reverse.add_argument(
        "--reversed-at",
        default=None,
        dest="reversed_at",
        help="the day the note was taken back, when it is not today",
    )
    reverse.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what the reversal would leave owing, and change nothing",
    )
    reverse.set_defaults(handler=_reverse)

    _add_list(actions)

    for_invoice = actions.add_parser("for-invoice", help="list the credits against one invoice")
    for_invoice.add_argument("--invoice", required=True, dest="invoice_id")
    for_invoice.add_argument(
        "--out", default=None, help="write the credits against the invoice as a page to send"
    )
    for_invoice.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    for_invoice.set_defaults(handler=_for_invoice)


def _add_list(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the list command and every cut of it."""

    listing = actions.add_parser("list", help="list the credit notes at a facility")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    listing.add_argument(
        "--raised-before", default=None, dest="raised_before", help="only notes raised by this day"
    )
    listing.add_argument(
        "--raised-after",
        default=None,
        dest="raised_after",
        help="only notes raised on or after this day",
    )
    listing.add_argument(
        "--reversed",
        action="store_true",
        dest="reversed_only",
        help="only the notes the site took back",
    )
    listing.add_argument(
        "--by-carrier",
        action="store_true",
        dest="by_carrier",
        help="add the notes up per carrier",
    )
    listing.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="add the notes up by the month each was raised in",
    )
    listing.add_argument("--out", default=None, help="write the notes as the sheet a site files")
    listing.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    listing.add_argument(
        "--export", default=None, dest="export_path", help="write the notes as CSV"
    )
    listing.set_defaults(handler=_list)


def _day(context: Context, value: str | None) -> datetime | None:
    """The day the operator gave, read in their clock, or None for today."""

    return None if value is None else local_instant(context, value)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        return _add_preview(context, args, out)
    note = issue_credit_note(
        context.database,
        args.invoice_id,
        amount=args.amount,
        reason=args.reason,
        actor=context.actor,
        moment=_day(context, args.raised_at),
    )
    return emit_created(
        context,
        out,
        data=payload(note),
        text=f"credit {note.number} reduces the invoice by {money(note.amount_cents)}",
    )


def _add_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what raising the credit would leave owing, without raising it."""

    plan = plan_credit(context.database, args.invoice_id, amount=args.amount, reason=args.reason)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "invoice_id": plan.invoice.id,
                "invoice": plan.invoice.number,
                "amount_cents": plan.amount_cents,
                "tax_cents": plan.tax_cents,
                "reason": plan.reason,
                "owed_after_cents": plan.owed_after_cents,
                "reopens": plan.reopens,
            },
        )
    out.write(
        f"would credit {money(plan.amount_cents)} on {plan.invoice.number} "
        f"(tax part {money(plan.tax_cents)}): it would owe "
        f"{money(plan.owed_after_cents)}"
        f"{' and go back to issued' if plan.reopens else ''}; nothing changed\n"
    )
    return int(ExitStatus.OK)


def _reverse(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        return _reverse_preview(context, args, out)
    note = reverse_credit_note(
        context.database,
        args.note_id,
        reason=args.reason,
        actor=context.actor,
        moment=_day(context, args.reversed_at),
    )
    return emit_created(
        context,
        out,
        data=payload(note),
        text=f"credit {note.number} is reversed; the invoice owes it again",
    )


def _reverse_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    plan = plan_credit_reversal(context.database, args.note_id, reason=args.reason)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "number": plan.note.number,
                "amount_cents": plan.note.amount_cents,
                "reason": plan.reason,
                "invoice": plan.invoice.number,
                "invoice_status": plan.invoice.status,
                "reopens": plan.reopens,
                "owed_after_cents": plan.owed_after_cents,
            },
        )
    out.write(
        f"would reverse credit {plan.note.number} ({money(plan.note.amount_cents)}): "
        f"invoice {plan.invoice.number} owes {money(plan.owed_after_cents)}"
        f"{' and goes back to issued' if plan.reopens else ''}; nothing changed\n"
    )
    return int(ExitStatus.OK)
