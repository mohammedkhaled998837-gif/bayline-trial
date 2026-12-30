"""Taking money back off an invoice, and spreading a receipt over the oldest bills.

Settling from the money on account answers one question; these two answer the other two the
desk asks about a receipt it already has: where the remainder should go, and how to undo an
allocation that was made against the wrong bill. Each comes with the preview that says what
it would leave owing before anything is written.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import payment_views
from bayline.cli.commands.kit import Context, ExitStatus, money, repositories, write_json
from bayline.services.payment_plans import plan_unallocation
from bayline.services.payments import (
    allocations_for_payment,
    spread_payment,
    spread_preview,
    unapply_payment,
)


def _spread(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        return _spread_preview(context, args, out)
    applied = spread_payment(context.database, args.payment_id, actor=context.actor)
    receipt = repositories.payments.get(context.database, args.payment_id)
    allocations = allocations_for_payment(context.database, receipt.id)
    if context.as_json:
        return write_json(
            out,
            {
                "applied": [
                    {"invoice_id": invoice_id, "amount_cents": amount_cents}
                    for invoice_id, amount_cents in applied
                ],
                **payment_views.payload(context, receipt, allocations, []),
            },
        )
    for invoice_id, amount_cents in applied:
        invoice = repositories.invoices.get(context.database, invoice_id)
        out.write(f"{invoice.number}: {money(amount_cents)}\n")
    left = payment_views.unallocated(context, receipt, allocations)
    out.write(f"applied to {len(applied)} invoice(s), {money(left)} left\n")
    return int(ExitStatus.OK)


def _spread_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    plan = spread_preview(context.database, args.payment_id)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "would_apply": [
                    {
                        "invoice_id": invoice_id,
                        "number": repositories.invoices.get(context.database, invoice_id).number,
                        "amount_cents": amount_cents,
                    }
                    for invoice_id, amount_cents in plan
                ],
            },
        )
    for invoice_id, amount_cents in plan:
        invoice = repositories.invoices.get(context.database, invoice_id)
        out.write(f"{invoice.number}: {money(amount_cents)}\n")
    out.write(
        f"would apply to {len(plan)} invoice(s), "
        f"{money(sum(amount for _, amount in plan))} in all; nothing changed\n"
    )
    return int(ExitStatus.OK)


def _unapply(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        return _unapply_preview(context, args, out)
    receipt = unapply_payment(
        context.database,
        args.payment_id,
        args.invoice_id,
        amount=args.amount,
        reason=args.reason,
        actor=context.actor,
    )
    allocations = allocations_for_payment(context.database, receipt.id)
    refunds = repositories.refunds.list_for_payment(context.database, receipt.id)
    if context.as_json:
        return write_json(out, payment_views.payload(context, receipt, allocations, refunds))
    left = money(payment_views.unallocated(context, receipt, allocations))
    out.write(f"taken off the invoice, {left} of the receipt left to apply\n")
    return int(ExitStatus.OK)


def _unapply_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what taking part of a receipt back off an invoice would leave owing."""

    plan = plan_unallocation(context.database, args.payment_id, args.invoice_id, amount=args.amount)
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
                "reopens": plan.reopens,
            },
        )
    out.write(
        f"would take {money(plan.amount_cents)} off invoice {plan.invoice.number}: "
        f"it would owe {money(plan.owed_after_cents)}"
        f"{' and go back to issued' if plan.reopens else ''}; nothing changed\n"
    )
    return int(ExitStatus.OK)
