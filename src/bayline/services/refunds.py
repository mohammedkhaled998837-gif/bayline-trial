"""Refund use cases: send money back against an invoice, then read it back."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.invoicing import Invoice
from bayline.domain.payments import Payment
from bayline.domain.refunds import (
    Refund,
    draft_receipt_refund,
    draft_refund,
    sent_back_on,
)
from bayline.errors import ValidationError
from bayline.services.audit import record as record_audit
from bayline.services.billing import outstanding_for, reopen_if_owing
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def create_refund(
    database: Database,
    invoice_id: str,
    *,
    amount: object,
    reason: object,
    refunded_at: datetime | None = None,
    actor: object,
    moment: datetime | None = None,
) -> Refund:
    """Send part of what an invoice received back to the carrier."""

    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        credited = repositories.credit_notes.credited_total_cents(database, invoice_id)
        paid = repositories.payments.paid_total_cents(database, invoice_id)
        refunded = repositories.refunds.refunded_total_cents(database, invoice_id)
        amount_cents, note_reason = draft_refund(
            amount=amount,
            reason=reason,
            invoice=invoice,
            credited_cents=credited,
            paid_cents=paid,
            refunded_cents=refunded,
        )
        refund = repositories.refunds.insert(
            database,
            facility_id=invoice.facility_id,
            invoice_id=invoice.id,
            carrier_id=invoice.carrier_id,
            amount_cents=amount_cents,
            reason=note_reason,
            refunded_at=sent_back_on(occurred_at, refunded_at),
            moment=occurred_at,
        )
        invoice = reopen_if_owing(database, invoice, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="refund.create",
            entity_type="invoice",
            entity_id=invoice.id,
            detail={
                "number": invoice.number,
                "refund": refund.id,
                "amount_cents": amount_cents,
                "reason": note_reason,
                "paid_before_cents": paid,
                "refunded_before_cents": refunded,
                "credited_before_cents": credited,
                "reopened": invoice.status == "issued",
            },
            occurred_at=occurred_at,
        )
    return refund


def refund_preview(
    database: Database,
    *,
    invoice_id: str | None = None,
    payment_id: str | None = None,
    amount: object,
    reason: object,
) -> tuple[int, str]:
    """What a refund would send back, and what it would leave, without sending anything.

    The validation is the same one the command runs - ``draft_refund`` for an invoice,
    ``draft_receipt_refund`` for a receipt - so a preview refuses exactly what the command
    would refuse. The figure it answers with is the amount that would go out, after the
    rules have had their say.
    """

    if (invoice_id is None) == (payment_id is None):
        raise ValidationError("give exactly one of --invoice or --payment")
    if payment_id is not None:
        receipt = repositories.payments.get(database, payment_id)
        allocated = repositories.payment_allocations.allocated_total_cents(database, payment_id)
        refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
        return draft_receipt_refund(
            amount=amount,
            reason=reason,
            receipt_amount_cents=receipt.amount_cents,
            allocated_cents=allocated,
            refunded_cents=refunded,
        )
    invoice = repositories.invoices.get(database, invoice_id or "")
    return draft_refund(
        amount=amount,
        reason=reason,
        invoice=invoice,
        credited_cents=repositories.credit_notes.credited_total_cents(database, invoice.id),
        paid_cents=repositories.payments.paid_total_cents(database, invoice.id),
        refunded_cents=repositories.refunds.refunded_total_cents(database, invoice.id),
    )


@dataclass(frozen=True, slots=True)
class RefundPlan:
    """What sending money back would leave behind, before it is sent.

    A refund either reopens a bill or hands back money the site was holding, and which of the
    two it does is the thing a bookkeeper wants to know first: the figures beside the amount are
    the ones the invoice screen and the receipt screen will show afterwards.
    """

    amount_cents: int
    reason: str
    invoice: Invoice | None
    receipt: Payment | None
    owed_after_cents: int
    receipt_left_after_cents: int

    @property
    def reopens(self) -> bool:
        """Whether the refund puts a closed invoice back on the chase list."""

        return self.invoice is not None and self.owed_after_cents > 0


def plan_refund(
    database: Database,
    *,
    invoice_id: str | None = None,
    payment_id: str | None = None,
    amount: object,
    reason: object,
) -> RefundPlan:
    """Work out a refund without sending it, with what it leaves behind."""

    amount_cents, note_reason = refund_preview(
        database, invoice_id=invoice_id, payment_id=payment_id, amount=amount, reason=reason
    )
    if payment_id is not None:
        receipt = repositories.payments.get(database, payment_id)
        allocated = repositories.payment_allocations.allocated_total_cents(database, payment_id)
        refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
        return RefundPlan(
            amount_cents=amount_cents,
            reason=note_reason,
            invoice=None,
            receipt=receipt,
            owed_after_cents=0,
            receipt_left_after_cents=max(
                receipt.amount_cents - allocated - refunded - amount_cents, 0
            ),
        )
    invoice = repositories.invoices.get(database, invoice_id or "")
    owed = outstanding_for(database, invoice)
    return RefundPlan(
        amount_cents=amount_cents,
        reason=note_reason,
        invoice=invoice,
        receipt=None,
        owed_after_cents=owed + amount_cents,
        receipt_left_after_cents=0,
    )


def refund_unapplied(
    database: Database,
    payment_id: str,
    *,
    amount: object,
    reason: object,
    refunded_at: datetime | None = None,
    actor: object,
    moment: datetime | None = None,
) -> Refund:
    """Send back money that arrived on a receipt and reached no invoice.

    The invoice it was received against does not owe anything again: the money
    never reduced it. What changes is the receipt's remainder, so the refund names
    the receipt and the balance rules leave the invoice alone.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        receipt = repositories.payments.get(database, payment_id)
        allocated = repositories.payment_allocations.allocated_total_cents(database, payment_id)
        refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
        amount_cents, note_reason = draft_receipt_refund(
            amount=amount,
            reason=reason,
            receipt_amount_cents=receipt.amount_cents,
            allocated_cents=allocated,
            refunded_cents=refunded,
        )
        refund = repositories.refunds.insert(
            database,
            facility_id=receipt.facility_id,
            # The invoice this receipt arrived against never had this money applied to
            # it, so the refund names the receipt alone: naming the invoice would put a
            # refund on a bill whose balance did not move, and would take the money out
            # of the on-account column it belongs in.
            invoice_id=None,
            carrier_id=receipt.carrier_id,
            amount_cents=amount_cents,
            reason=note_reason,
            refunded_at=sent_back_on(occurred_at, refunded_at),
            moment=occurred_at,
            payment_id=payment_id,
        )
        record_audit(
            database,
            actor=actor,
            action="refund.unapplied",
            entity_type="invoice",
            entity_id=receipt.invoice_id or receipt.facility_id,
            detail={
                "receipt": payment_id,
                "refund": refund.id,
                "amount_cents": amount_cents,
                "reason": note_reason,
                "allocated_cents": allocated,
                "refunded_before_cents": refunded,
            },
            occurred_at=occurred_at,
        )
    return refund


def refunds_for_invoice(database: Database, invoice_id: str) -> list[Refund]:
    """Every refund against one invoice, oldest first."""

    repositories.invoices.get(database, invoice_id)
    return repositories.refunds.list_for_invoice(database, invoice_id)
