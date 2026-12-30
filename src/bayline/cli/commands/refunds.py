"""Refund commands: sending money back to a carrier against an invoice."""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    moment,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.render import dump, emit_created
from bayline.domain.refunds import Refund
from bayline.services.exchange_export_trails import export_refund_list
from bayline.services.refunds import (
    create_refund,
    plan_refund,
    refund_unapplied,
    refunds_for_invoice,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``refund`` command group."""

    group = subparsers.add_parser("refund", help="send money back to a carrier")
    actions = group.add_subparsers(dest="refund_command", metavar="ACTION")

    create = actions.add_parser("create", help="send money back against an invoice or a receipt")
    create.add_argument("--invoice", dest="invoice_id", help="refund money this invoice received")
    create.add_argument(
        "--payment", dest="payment_id", help="refund money on account from this receipt"
    )
    create.add_argument("--amount", required=True)
    create.add_argument("--reason", required=True)
    create.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what would go back, and change nothing",
    )
    create.add_argument(
        "--refunded-at",
        default=None,
        dest="refunded_at",
        help="the day the money went back, when it is not today",
    )
    create.set_defaults(handler=_create)

    listing = actions.add_parser("list", help="list the refunds against an invoice or a receipt")
    listing.add_argument("--invoice", dest="invoice_id", help="money this invoice received")
    listing.add_argument("--payment", dest="payment_id", help="money on account from this receipt")
    listing.add_argument(
        "--export", default=None, dest="export_path", help="write the refunds as CSV"
    )
    listing.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    listing.set_defaults(handler=_list)


def _create(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if (args.invoice_id is None) == (args.payment_id is None):
        raise ValidationError("give exactly one of --invoice or --payment")
    if args.dry_run:
        return _create_preview(context, args, out)
    if args.payment_id is not None:
        refund = refund_unapplied(
            context.database,
            args.payment_id,
            amount=args.amount,
            reason=args.reason,
            refunded_at=_day(context, args.refunded_at),
            actor=context.actor,
        )
        return emit_created(
            context,
            out,
            data=payload(refund),
            text=f"refunded {money(refund.amount_cents)} of the money on account",
        )
    refund = create_refund(
        context.database,
        args.invoice_id,
        amount=args.amount,
        reason=args.reason,
        refunded_at=_day(context, args.refunded_at),
        actor=context.actor,
    )
    return emit_created(
        context,
        out,
        data=payload(refund),
        text=f"refunded {money(refund.amount_cents)} against the invoice",
    )


def _create_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what sending the money back would do, without sending it."""

    plan = plan_refund(
        context.database,
        invoice_id=args.invoice_id,
        payment_id=args.payment_id,
        amount=args.amount,
        reason=args.reason,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "amount_cents": plan.amount_cents,
                "reason": plan.reason,
                "invoice": None if plan.invoice is None else plan.invoice.number,
                "receipt_id": None if plan.receipt is None else plan.receipt.id,
                "owed_after_cents": plan.owed_after_cents,
                "receipt_left_after_cents": plan.receipt_left_after_cents,
                "reopens": plan.reopens,
            },
        )
    if plan.invoice is not None:
        out.write(
            f"would send back {money(plan.amount_cents)} ({plan.reason}) against "
            f"{plan.invoice.number}: it would owe {money(plan.owed_after_cents)}"
            f"{' and go back to issued' if plan.reopens else ''}; nothing changed\n"
        )
        return int(ExitStatus.OK)
    out.write(
        f"would send back {money(plan.amount_cents)} ({plan.reason}) from the receipt, "
        f"leaving {money(plan.receipt_left_after_cents)} of it unapplied; nothing changed\n"
    )
    return int(ExitStatus.OK)


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if (args.invoice_id is None) == (args.payment_id is None):
        raise ValidationError("give exactly one of --invoice or --payment")
    if args.export_path is not None:
        return write_page(
            out,
            export_refund_list(
                context.database, invoice_id=args.invoice_id, payment_id=args.payment_id
            ),
            args.export_path,
            "wrote the refunds",
            force=getattr(args, "force", False),
        )
    if args.payment_id is not None:
        refunds = repositories.refunds.list_for_payment(context.database, args.payment_id)
    else:
        refunds = refunds_for_invoice(context.database, args.invoice_id)
    if context.as_json:
        body = dump([payload(refund) for refund in refunds])
    elif not refunds:
        body = "no refunds against this invoice"
    else:
        body = table(
            ("REFUNDED", "AMOUNT", "REASON", "INVOICE"),
            [
                (
                    moment(refund.refunded_at, context.zone),
                    money(refund.amount_cents),
                    refund.reason,
                    _invoice_number(context, refund),
                )
                for refund in refunds
            ],
        )
    out.write(body + "\n")
    return int(ExitStatus.OK)


def _day(context: Context, value: str | None) -> datetime | None:
    """The day the money went back, read in the operator's clock, or None for today."""

    return None if value is None else local_instant(context, value)


def _invoice_number(context: Context, refund: Refund) -> str:
    """The invoice a refund names, or the receipt it came out of when it names none."""

    if refund.invoice_id is None:
        return refund.payment_id or ""
    return repositories.invoices.get(context.database, refund.invoice_id).number


def payload(refund: Refund) -> dict[str, object]:
    """The JSON shape of a refund."""

    return {
        "id": refund.id,
        "invoice_id": refund.invoice_id,
        "carrier_id": refund.carrier_id,
        "amount_cents": refund.amount_cents,
        "payment_id": refund.payment_id,
        "reason": refund.reason,
        "refunded_at": refund.refunded_at.isoformat(),
    }
