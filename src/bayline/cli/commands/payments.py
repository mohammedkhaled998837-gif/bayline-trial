"""Payment commands: apply one receipt to the invoices it actually settles.

A cheque from a carrier usually covers several invoices at once, so a receipt and
the invoices it pays are two different facts. These commands read and write the
second one.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import (
    payment_remittances,
    payment_views,
    payments_apply,
    payments_holding,
)
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    money,
    repositories,
    write_json,
)
from bayline.domain.payments import Payment
from bayline.services.payment_plans import plan_allocation
from bayline.services.payments import (
    allocate_payment,
    allocations_for_payment,
    receive_on_account,
    receive_payment,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``payment`` command group."""

    group = subparsers.add_parser("payment", help="apply a receipt to the invoices it settles")
    actions = group.add_subparsers(dest="payment_command", metavar="ACTION")

    receive = actions.add_parser("receive", help="record money that arrived, before allocating it")
    receive.add_argument("--invoice", dest="invoice_id", help="the bill it arrived against")
    receive.add_argument(
        "--carrier", dest="carrier_id", help="whose money it is, when no bill exists"
    )
    receive.add_argument("--facility", dest="facility_id", help="the site that received it")
    receive.add_argument("--amount", required=True)
    receive.add_argument("--reference", default=None)
    receive.add_argument(
        "--received-at",
        default=None,
        dest="received_at",
        help="the day the money arrived, when it is not today",
    )
    receive.set_defaults(handler=_receive)

    allocate = actions.add_parser("allocate", help="apply part of a receipt to one invoice")
    allocate.add_argument("--id", required=True, dest="payment_id")
    allocate.add_argument("--invoice", required=True, dest="invoice_id")
    allocate.add_argument("--amount", required=True, help="how much of the receipt to apply")
    allocate.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what the allocation would leave owing, and change nothing",
    )
    allocate.set_defaults(handler=_allocate)

    payments_apply.register(actions)

    _receipt_readers(actions)


def _receipt_readers(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The commands that read one receipt back: its allocations, its trail, its advice."""

    show = actions.add_parser("show", help="what one receipt has been applied to")
    show.add_argument("--id", required=True, dest="payment_id")
    show.add_argument("--out", default=None, help="write the position as a page to send")
    show.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    show.set_defaults(handler=payment_views.show)

    history = actions.add_parser("history", help="everything that happened to one receipt")
    history.add_argument("--id", required=True, dest="payment_id")
    history.add_argument("--out", default=None, help="write the trail as a page to send")
    history.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    history.add_argument(
        "--export", default=None, dest="export_path", help="write the trail as CSV"
    )
    history.set_defaults(handler=payment_views.history)

    payments_holding.register_unapplied(actions)

    advice = actions.add_parser(
        "remittance", help="what one payment settled, or what a carrier paid in a window"
    )
    advice.add_argument("--id", default=None, dest="payment_id")
    advice.add_argument(
        "--by-carrier",
        action="store_true",
        dest="by_carrier",
        help="every receipt one carrier sent in a window",
    )
    advice.add_argument("--facility", default=None, dest="facility_id")
    advice.add_argument("--carrier", default=None, dest="carrier_id")
    advice.add_argument(
        "--after", default=None, help="only receipts that arrived on or after this day"
    )
    advice.add_argument(
        "--before", default=None, help="only receipts that arrived on or before this day"
    )
    advice.add_argument("--out", default=None, help="write the advice as a page to send")
    advice.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    advice.add_argument(
        "--export", default=None, dest="export_path", help="write the advice as CSV rows"
    )
    advice.set_defaults(handler=payment_remittances.remittance)


def _receive(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.invoice_id is not None and args.carrier_id is not None:
        raise ValidationError("give --invoice, or --carrier and --facility, not both")
    if args.invoice_id is None:
        if args.carrier_id is None or args.facility_id is None:
            raise ValidationError("give --invoice, or --carrier and --facility")
        receipt = receive_on_account(
            context.database,
            facility_id=args.facility_id,
            carrier_id=args.carrier_id,
            amount=args.amount,
            reference=args.reference,
            received_at=payment_views.arrival(context, args.received_at),
            actor=context.actor,
        )
        return _received(context, out, receipt)
    receipt = receive_payment(
        context.database,
        args.invoice_id,
        amount=args.amount,
        reference=args.reference,
        received_at=payment_views.arrival(context, args.received_at),
        actor=context.actor,
    )
    return _received(context, out, receipt)


def _received(context: Context, out: TextIO, receipt: Payment) -> int:
    if context.as_json:
        return write_json(
            out,
            {
                "id": receipt.id,
                "invoice_id": receipt.invoice_id,
                "carrier_id": receipt.carrier_id,
                "facility_id": receipt.facility_id,
                "amount_cents": receipt.amount_cents,
                "reference": receipt.reference,
                "unallocated_cents": receipt.amount_cents,
            },
        )
    where = "on account" if receipt.invoice_id is None else "against the invoice"
    out.write(
        f"received {money(receipt.amount_cents)} as {receipt.id} {where}, nothing applied yet\n"
    )
    return int(ExitStatus.OK)


def _allocate(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        return _allocate_preview(context, args, out)
    receipt = allocate_payment(
        context.database,
        args.payment_id,
        args.invoice_id,
        amount=args.amount,
        actor=context.actor,
    )
    allocations = allocations_for_payment(context.database, receipt.id)
    refunds = repositories.refunds.list_for_payment(context.database, receipt.id)
    if context.as_json:
        return write_json(out, payment_views.payload(context, receipt, allocations, refunds))
    left = money(payment_views.unallocated(context, receipt, allocations))
    out.write(f"applied to {len(allocations)} invoice(s), {left} left\n")
    return int(ExitStatus.OK)


def _allocate_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what applying this amount would do, without applying it."""

    plan = plan_allocation(context.database, args.payment_id, args.invoice_id, amount=args.amount)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "payment_id": plan.payment.id,
                "invoice_id": plan.invoice.id,
                "invoice": plan.invoice.number,
                "amount_cents": plan.amount_cents,
                "owed_after_cents": plan.owed_after_cents,
                "settles": plan.settles,
                "receipt_left_after_cents": plan.receipt_left_after_cents,
            },
        )
    out.write(
        f"would apply {money(plan.amount_cents)} to invoice {plan.invoice.number}: "
        f"it would owe {money(plan.owed_after_cents)}"
        f"{' and close' if plan.settles else ''}, "
        f"receipt left {money(plan.receipt_left_after_cents)}; nothing changed\n"
    )
    return int(ExitStatus.OK)
