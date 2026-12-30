"""The invoice commands that move money: show, issue, pay, preview and void."""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import TextIO

from bayline.cli.commands import invoice_views, reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_calendar_day,
    local_instant,
    moment,
    money,
    repositories,
    table,
    write_json,
)
from bayline.domain.promises import Promise
from bayline.domain.refunds import Refund
from bayline.services.billing import outstanding_cents as outstanding
from bayline.services.invoicing import (
    issue_and_settle,
    issue_invoice,
    void_invoice,
)
from bayline.services.invoicing import issue_preview as preview_issue
from bayline.services.invoicing import void_preview as preview_void
from bayline.services.payment_plans import plan_payment
from bayline.services.payments import record_payment
from bayline.services.promises import (
    break_promise,
    keep_promise,
    promise_invoice,
    promises_for_invoice,
)
from bayline.services.refunds import refunds_for_invoice
from bayline.services.statements import held_for_carrier
from bayline.services.write_offs import reverse_write_off as undo_write_off
from bayline.services.write_offs import write_off_invoice


def show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """One invoice as a table, JSON, or the page a carrier is sent."""

    invoice = repositories.invoices.get(context.database, args.invoice_id)
    balance = invoice_views.balance(database=context.database, invoice=invoice)
    held = held_for_carrier(context.database, invoice.carrier_id)
    refunds = refunds_for_invoice(context.database, invoice.id)
    promised = promises_for_invoice(context.database, invoice.id)
    if context.as_json:
        return write_json(
            out,
            invoice_views.payload(
                invoice,
                figures=balance,
                on_account_cents=held,
                refunds=refunds,
                promises=promised,
            ),
        )
    carrier = reports_shared.carrier_code(context, invoice.carrier_id)
    out.write(f"{invoice_views.summary(invoice, False, zone=context.zone)} for {carrier}\n")
    rows = [
        (
            str(line.position),
            line.kind,
            line.description,
            money(line.unit_rate_cents),
            money(line.amount_cents),
        )
        for line in invoice.lines
    ]
    out.write(table(("POS", "KIND", "DESCRIPTION", "RATE", "AMOUNT"), rows) + "\n")
    out.write(f"subtotal {money(invoice.subtotal_cents)}\n")
    out.write(f"tax      {money(invoice.tax_cents)}\n")
    out.write(f"total    {money(invoice.total_cents)}\n")
    out.write(f"credited {money(balance.credited_cents)}\n")
    out.write(f"received {money(balance.paid_cents)}\n")
    if balance.written_off_cents:
        # A debt the site gave up on: without this line the balance looks short for no
        # reason, and the operator cannot tell a write-off from a missing receipt.
        out.write(f"written  {money(balance.written_off_cents)}\n")
    out.write(f"balance  {money(balance.outstanding_cents)}\n")
    _refund_rows(context, out, refunds)
    _promise_rows(out, promised)
    if held:
        # Money this carrier already paid that no invoice used. Naming it here is the
        # difference between a chase call and a collection call.
        out.write(f"on account {money(held)} held for this carrier, not applied\n")
    return int(ExitStatus.OK)


def _refund_rows(context: Context, out: TextIO, refunds: list[Refund]) -> None:
    """The money this invoice sent back, named so a chase call has the list.

    The balance already counts it, and a carrier asking which payments went home gets the
    answer on the page the operator already has.
    """

    if not refunds:
        return
    out.write(
        table(
            ("SENT BACK", "AMOUNT", "REASON"),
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


def _promise_rows(out: TextIO, rows: list[Promise]) -> None:
    """The days this carrier said it would pay, and how each one ended.

    An open promise is the site's own word that it is waiting, so the call about a late bill
    starts from this table.
    """

    if not rows:
        return
    out.write(
        table(
            ("PROMISED FOR", "AMOUNT", "STATE", "NOTE"),
            [
                (
                    promise.promised_for.isoformat(),
                    money(promise.amount_cents),
                    promise.state,
                    promise.note,
                )
                for promise in rows
            ],
        )
        + "\n"
    )


def issue_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what issuing a draft would leave due, and whether the limit would stop it."""

    plan = preview_issue(context.database, args.invoice_id, term=args.term)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "invoice_id": args.invoice_id,
                "invoice": plan.number,
                "total_cents": plan.total_cents,
                "due_at": plan.due_at.isoformat(),
                "owed_cents": plan.owed_cents,
                "limit_cents": plan.limit_cents,
                "over_limit": plan.over_limit,
            },
        )
    out.write(
        f"would issue {plan.number} for {money(plan.total_cents)}, "
        f"due {moment(plan.due_at, context.zone)}\n"
    )
    if plan.limit_cents <= 0:
        out.write(f"carrier owes {money(plan.owed_cents)} with no credit limit set\n")
    else:
        verdict = "over the limit" if plan.over_limit else "inside the limit"
        out.write(
            f"carrier owes {money(plan.owed_cents)} of {money(plan.limit_cents)}: {verdict}\n"
        )
    return int(ExitStatus.OK)


def issue(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Issue a draft so it can be billed and paid."""

    if args.dry_run:
        return issue_preview(context, args, out)
    if not args.apply_held:
        invoice = issue_invoice(
            context.database, args.invoice_id, term=args.term, actor=context.actor
        )
        out.write(invoice_views.summary(invoice, context.as_json, zone=context.zone) + "\n")
        return int(ExitStatus.OK)
    invoice, applied = issue_and_settle(context.database, args.invoice_id, actor=context.actor)
    applied_cents = sum(amount_cents for _payment_id, amount_cents in applied)
    if context.as_json:
        return write_json(
            out,
            {
                "id": invoice.id,
                "number": invoice.number,
                "status": invoice.status,
                "applied_cents": applied_cents,
                "receipts": len(applied),
                "outstanding_cents": outstanding(context.database, invoice.id),
            },
        )
    out.write(f"{invoice_views.summary(invoice, False, zone=context.zone)} for the carrier\n")
    out.write(
        f"applied {money(applied_cents)} from {len(applied)} receipt(s) on account; "
        f"{invoice.status} with {money(outstanding(context.database, invoice.id))} left\n"
    )
    return int(ExitStatus.OK)


def pay(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Record money against an invoice and close it when it is covered."""

    if args.dry_run:
        return pay_preview(context, args, out)
    amount = args.amount
    if amount is None:
        amount = outstanding(context.database, args.invoice_id)
    record_payment(
        context.database,
        args.invoice_id,
        amount=amount,
        reference=args.reference,
        actor=context.actor,
    )
    invoice = repositories.invoices.get(context.database, args.invoice_id)
    remaining = outstanding(context.database, args.invoice_id)
    if context.as_json:
        return write_json(out, {**invoice_views.payload(invoice), "outstanding_cents": remaining})
    out.write(invoice_views.summary(invoice, as_json=False, zone=context.zone) + "\n")
    out.write(f"outstanding {money(remaining)}\n")
    return int(ExitStatus.OK)


def pay_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what recording the payment would leave owing, without recording it."""

    plan = plan_payment(
        context.database, args.invoice_id, amount=args.amount, reference=args.reference
    )
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "invoice_id": plan.invoice.id,
                "invoice": plan.invoice.number,
                "amount_cents": plan.amount_cents,
                "reference": plan.reference,
                "owed_after_cents": plan.owed_after_cents,
                "settles": plan.settles,
            },
        )
    out.write(
        f"would record {money(plan.amount_cents)} against {plan.invoice.number}: "
        f"it would owe {money(plan.owed_after_cents)}"
        f"{' and close' if plan.settles else ''}; nothing changed\n"
    )
    return int(ExitStatus.OK)


def void_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What voiding would take apart, without voiding anything."""

    preview = preview_void(context.database, args.invoice_id)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "number": preview.number,
                "total_cents": preview.total_cents,
                "applied_cents": preview.applied_cents,
                "credited_cents": preview.credited_cents,
                "credit_notes": preview.credit_notes,
                "receipts_to_detach": list(preview.receipts_to_detach),
                "written_off_cents": preview.written_off_cents,
                "open_promises": preview.open_promises,
                "blocked": preview.blocked,
            },
        )
    out.write(f"invoice {preview.number}, total {money(preview.total_cents)}\n")
    out.write(
        f"credit notes {preview.credit_notes} ({money(preview.credited_cents)}), "
        f"money applied {money(preview.applied_cents)}\n"
    )
    out.write(f"{preview.receipts_count} receipt(s) would go back to being held on account\n")
    if preview.written_off_cents:
        out.write(f"written off {money(preview.written_off_cents)}\n")
    if preview.open_promises:
        out.write(f"{preview.open_promises} open promise(s) on this invoice\n")
    if preview.blocked:
        out.write("the void would be refused: money or a decision was recorded on this invoice\n")
    else:
        out.write("nothing changed (dry run)\n")
    return int(ExitStatus.OK)


def void(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Void an invoice raised in error, or say what voiding would take apart."""

    if args.dry_run:
        return void_preview(context, args, out)
    invoice = void_invoice(context.database, args.invoice_id, actor=context.actor)
    out.write(invoice_views.summary(invoice, context.as_json, zone=context.zone) + "\n")
    return int(ExitStatus.OK)


def write_off(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Record the part of an invoice the site has stopped carrying."""

    written = write_off_invoice(
        context.database,
        args.invoice_id,
        amount=args.amount,
        reason=args.reason,
        written_at=_day(context, args.written_at),
        actor=context.actor,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "id": written.id,
                "invoice_id": written.invoice_id,
                "amount_cents": written.amount_cents,
                "reason": written.reason,
                "written_at": written.written_at.isoformat(),
            },
        )
    invoice = repositories.invoices.get(context.database, args.invoice_id)
    left = outstanding(context.database, invoice.id)
    out.write(
        f"wrote off {money(written.amount_cents)} of {invoice.number}; "
        f"{money(left)} is still owed\n"
    )
    return int(ExitStatus.OK)


def _day(context: Context, text: str | None) -> datetime | None:
    """The day an action was taken, read in the operator's clock."""

    return None if text is None else local_instant(context, text)


def reverse_write_off(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Take a write-off back, so the invoice is owed again."""

    reversed_row = undo_write_off(
        context.database,
        args.write_off_id,
        reason=args.reason,
        actor=context.actor,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "id": reversed_row.id,
                "invoice_id": reversed_row.invoice_id,
                "amount_cents": reversed_row.amount_cents,
                "reversed_at": (
                    None
                    if reversed_row.reversed_at is None
                    else reversed_row.reversed_at.isoformat()
                ),
            },
        )
    left = outstanding(context.database, reversed_row.invoice_id)
    out.write(
        f"put {money(reversed_row.amount_cents)} back on the books; {money(left)} is owed again\n"
    )
    return int(ExitStatus.OK)


def promise(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Record the day a carrier said it would pay an invoice by."""

    promised = promise_invoice(
        context.database,
        args.invoice_id,
        amount=args.amount,
        promised_for=local_calendar_day(context, args.promised_for),
        note=args.note,
        actor=context.actor,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "id": promised.id,
                "invoice_id": promised.invoice_id,
                "amount_cents": promised.amount_cents,
                "promised_for": promised.promised_for.isoformat(),
                "note": promised.note,
                "state": promised.state,
            },
        )
    invoice = repositories.invoices.get(context.database, args.invoice_id)
    out.write(
        f"noted: {invoice.number} pays {money(promised.amount_cents)} by "
        f"{promised.promised_for.isoformat()}\n"
    )
    return int(ExitStatus.OK)


def promise_kept(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Record that the carrier paid on the day it promised."""

    kept = keep_promise(context.database, args.promise_id, actor=context.actor)
    if context.as_json:
        return write_json(
            out,
            {
                "id": kept.id,
                "invoice_id": kept.invoice_id,
                "state": kept.state,
                "kept_at": None if kept.kept_at is None else kept.kept_at.isoformat(),
            },
        )
    out.write(f"promise {kept.id} kept\n")
    return int(ExitStatus.OK)


def promise_broken(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Record that the promised day passed without the money."""

    broken = break_promise(
        context.database,
        args.promise_id,
        reason=args.reason,
        actor=context.actor,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "id": broken.id,
                "invoice_id": broken.invoice_id,
                "state": broken.state,
                "broken_reason": broken.broken_reason,
            },
        )
    out.write(f"promise {broken.id} marked broken: {broken.broken_reason}\n")
    return int(ExitStatus.OK)


def promises(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """List the days a carrier said it would pay one invoice by."""

    rows = promises_for_invoice(context.database, args.invoice_id)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "id": row.id,
                    "amount_cents": row.amount_cents,
                    "promised_for": row.promised_for.isoformat(),
                    "state": row.state,
                    "note": row.note,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no promises on this invoice\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("PROMISED FOR", "AMOUNT", "STATE", "NOTE"),
            [
                (row.promised_for.isoformat(), money(row.amount_cents), row.state, row.note)
                for row in rows
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)
