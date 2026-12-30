"""Reading a receipt back: what it settled, what happened to it, and the advice it produced.

A receipt is written once and read many times - by the bookkeeper checking an allocation, by
the carrier asking what a cheque covered - and none of those readers moves money. They live
apart from the commands that do, so the commands that write stay a screen long.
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
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.domain.documents import (
    render_receipt,
)
from bayline.domain.documents_position_dues import render_receipt_position
from bayline.domain.payments import Payment, unallocated_cents
from bayline.domain.refunds import Refund
from bayline.services.exchange_export_statement import (
    export_receipt_trail,
)
from bayline.services.payments import (
    allocations_for_payment,
)
from bayline.services.payments_receipts import (
    trail_for_receipt,
)


def show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What one receipt has been applied to, as a table, JSON or a page."""

    receipt = repositories.payments.get(context.database, args.payment_id)
    allocations = allocations_for_payment(context.database, receipt.id)
    refunds = repositories.refunds.list_for_payment(context.database, receipt.id)
    rows = []
    for invoice_id, amount in allocations:
        invoice = repositories.invoices.get(context.database, invoice_id)
        rows.append([invoice.number, invoice.status, money(amount)])
    if context.as_json:
        return write_json(out, payload(context, receipt, allocations, refunds))
    if args.out is not None:
        page = render_receipt_position(
            receipt=receipt,
            carrier=repositories.carriers.get(context.database, receipt.carrier_id),
            facility=repositories.facilities.get(context.database, receipt.facility_id),
            applied=[
                (
                    repositories.invoices.get(context.database, invoice_id).number,
                    repositories.invoices.get(context.database, invoice_id).status,
                    amount,
                )
                for invoice_id, amount in allocations
            ],
            refunds=[
                (refund.refunded_at, refund.amount_cents, refund.reason) for refund in refunds
            ],
            unallocated_cents=unallocated(context, receipt, allocations),
        )
        return write_page(
            out, page, args.out, "wrote the receipt position", force=getattr(args, "force", False)
        )
    carrier = reports_shared.carrier_code(context, receipt.carrier_id)
    out.write(f"receipt {receipt.id} for {carrier}: {money(receipt.amount_cents)}\n")
    if rows:
        out.write(table(["INVOICE", "STATUS", "APPLIED"], rows) + "\n")
    if refunds:
        # Money that came in on this receipt and went back out: it is not held, so
        # it is not part of the remainder, and a call about the cheque needs it.
        out.write(
            table(
                ["SENT BACK", "AMOUNT", "REASON"],
                [
                    (
                        moment(refund.refunded_at, context.zone),
                        money(refund.amount_cents),
                        refund.reason,
                    )
                    for refund in refunds
                ],
            )
            + "\n"
        )
    out.write(f"unallocated {money(unallocated(context, receipt, allocations))}\n")
    return int(ExitStatus.OK)


def history(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Everything that happened to one receipt, oldest first, as a trail or a page."""
    reports_shared.one_output(args)

    if args.export_path is not None:
        return write_page(
            out,
            export_receipt_trail(context.database, args.payment_id),
            args.export_path,
            "wrote the receipt trail",
            force=getattr(args, "force", False),
        )
    entries = trail_for_receipt(context.database, args.payment_id)
    receipt = repositories.payments.get(context.database, args.payment_id)
    if args.out is not None:
        page = render_receipt(
            entries,
            receipt=receipt,
            facility=repositories.facilities.get(context.database, receipt.facility_id),
            carrier=repositories.carriers.get(context.database, receipt.carrier_id),
        )
        return write_page(
            out, page, args.out, "wrote the receipt trail", force=getattr(args, "force", False)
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
                    "held_cents": entry.held_cents,
                }
                for entry in entries
            ],
        )
    out.write(
        table(
            ("WHEN", "KIND", "REFERENCE", "AMOUNT", "HELD"),
            [
                (
                    moment(entry.occurred_at, context.zone),
                    entry.kind,
                    entry.reference,
                    money(entry.amount_cents),
                    money(entry.held_cents),
                )
                for entry in entries
            ],
        )
        + "\n"
    )
    held = entries[-1].held_cents if entries else receipt.amount_cents
    out.write(f"still held {money(held)} of {money(receipt.amount_cents)}\n")
    return int(ExitStatus.OK)


def unallocated(context: Context, receipt: Payment, allocations: list[tuple[str, int]]) -> int:
    """How much of a receipt is still held: not applied to an invoice, not sent back."""

    return unallocated_cents(
        receipt,
        allocated_cents=sum(amount for _, amount in allocations),
        refunded_cents=repositories.refunds.refunded_from_receipt_cents(
            context.database, receipt.id
        ),
    )


def payload(
    context: Context,
    receipt: Payment,
    allocations: list[tuple[str, int]],
    refunds: list[Refund],
) -> dict[str, object]:
    """A receipt and the invoices it paid, the shape both commands answer with."""

    return {
        "id": receipt.id,
        "invoice_id": receipt.invoice_id,
        "amount_cents": receipt.amount_cents,
        "reference": receipt.reference,
        "allocations": [
            {"invoice_id": invoice_id, "amount_cents": amount} for invoice_id, amount in allocations
        ],
        "unallocated_cents": unallocated(context, receipt, allocations),
        "refunded_cents": sum(refund.amount_cents for refund in refunds),
        "refunds": [
            {
                "id": refund.id,
                "amount_cents": refund.amount_cents,
                "reason": refund.reason,
                "refunded_at": refund.refunded_at.isoformat(),
            }
            for refund in refunds
        ],
    }


def arrival(context: Context, value: str | None) -> datetime | None:
    """Read an arrival time in the caller's clock, or leave it out."""

    return None if value is None else local_instant(context, value)


def window_words(context: Context, after: datetime | None, before: datetime | None) -> str:
    """The window as a sentence, for the head of an advice page."""

    if after is None and before is None:
        return "every receipt on record"
    if after is None:
        return f"receipts up to {moment(before, context.zone) if before else 'today'}"
    if before is None:
        return f"receipts from {moment(after, context.zone)}"
    return f"receipts from {moment(after, context.zone)} to {moment(before, context.zone)}"
