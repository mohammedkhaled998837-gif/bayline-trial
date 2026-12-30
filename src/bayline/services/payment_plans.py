"""What a change to a payment would do, worked out before it is made.

Moving money is the moment a bookkeeper can quietly mis-settle a bill, so every command that
moves it can say what it would do first. Each plan here calls the same validation the write
calls and reads the balance from the invoice's own reader, so a preview cannot promise
something the command would then refuse, or a figure the invoice screen would not show.
"""

from __future__ import annotations

from dataclasses import dataclass

from bayline.domain.invoicing import Invoice
from bayline.domain.payments import (
    Payment,
    draft_allocation,
    draft_payment,
    draft_unallocation,
)
from bayline.services.billing import outstanding_for
from bayline.store import repositories
from bayline.store.db import Database


@dataclass(frozen=True, slots=True)
class AllocationPlan:
    """What applying part of a receipt to an invoice would do, before anything is written.

    The amount is the one `draft_allocation` would accept - it is the same call, so a preview
    cannot offer an allocation the command would then refuse - and the two figures beside it
    are what the invoice would owe afterwards and what the receipt would still hold.
    """

    payment: Payment
    invoice: Invoice
    amount_cents: int
    owed_after_cents: int
    receipt_left_after_cents: int

    @property
    def settles(self) -> bool:
        """Whether the allocation would close the invoice."""

        return self.owed_after_cents == 0


def plan_allocation(
    database: Database, payment_id: str, invoice_id: str, *, amount: object
) -> AllocationPlan:
    """Work out an allocation without writing it.

    A bookkeeper applying a cheque by hand wants to see what it does before it does it: which
    invoice it closes, what is left on the receipt, and whether the amount was even allowed.
    The validation is `draft_allocation`, the call the write makes, so a preview and the write
    cannot disagree about what is allowed or about how much.
    """

    receipt = repositories.payments.get(database, payment_id)
    invoice = repositories.invoices.get(database, invoice_id)
    credited = repositories.credit_notes.credited_total_cents(database, invoice_id)
    paid = repositories.payments.paid_total_cents(database, invoice_id)
    allocated = repositories.payment_allocations.allocated_total_cents(database, payment_id)
    refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
    amount_cents = draft_allocation(
        amount=amount,
        invoice=invoice,
        payment=receipt,
        credited_cents=credited,
        paid_cents=paid,
        allocated_cents=allocated,
        refunded_cents=refunded,
    )
    owed = outstanding_for(database, invoice)
    return AllocationPlan(
        payment=receipt,
        invoice=invoice,
        amount_cents=amount_cents,
        owed_after_cents=max(owed - amount_cents, 0),
        receipt_left_after_cents=max(receipt.amount_cents - allocated - refunded - amount_cents, 0),
    )


@dataclass(frozen=True, slots=True)
class UnallocationPlan:
    """What taking money back off an invoice would leave behind, before it is done.

    ``reopens`` is the part that surprises people: an invoice that was closed by the receipt
    goes back to issued when the money comes off it, and the balance it returns to is the one
    the invoice screen will then show.
    """

    payment: Payment
    invoice: Invoice
    amount_cents: int
    owed_after_cents: int
    reopens: bool

    @property
    def receipt_left_after_cents(self) -> int:
        """What the receipt would still have applied after the take-back."""

        return self.payment.amount_cents - self.amount_cents


def plan_unallocation(
    database: Database, payment_id: str, invoice_id: str, *, amount: object
) -> UnallocationPlan:
    """Work out taking part of a receipt back off an invoice, without doing it."""

    receipt = repositories.payments.get(database, payment_id)
    invoice = repositories.invoices.get(database, invoice_id)
    allocated = repositories.payment_allocations.allocated_between_cents(
        database, payment_id, invoice_id
    )
    amount_cents = draft_unallocation(
        amount=amount, invoice=invoice, payment=receipt, allocated_cents=allocated
    )
    owed = outstanding_for(database, invoice)
    return UnallocationPlan(
        payment=receipt,
        invoice=invoice,
        amount_cents=amount_cents,
        owed_after_cents=owed + amount_cents,
        reopens=invoice.status == "paid",
    )


@dataclass(frozen=True, slots=True)
class PaymentPlan:
    """What recording a payment against an invoice would leave owing, before it is recorded.

    The amount is the one `draft_payment` would accept, which is also what a bare
    `invoice pay` means by "pay it off": the figure the command would use when no amount was
    given, worked out before anything is written.
    """

    invoice: Invoice
    amount_cents: int
    reference: str | None
    owed_after_cents: int

    @property
    def settles(self) -> bool:
        """Whether the payment would close the invoice."""

        return self.owed_after_cents == 0


def plan_payment(
    database: Database, invoice_id: str, *, amount: object = None, reference: object = None
) -> PaymentPlan:
    """Work out recording a payment, without recording it."""

    invoice = repositories.invoices.get(database, invoice_id)
    credited = repositories.credit_notes.credited_total_cents(database, invoice_id)
    already = repositories.payments.paid_total_cents(database, invoice_id)
    owed = outstanding_for(database, invoice)
    amount_cents, note_reference = draft_payment(
        amount=owed if amount is None else amount,
        reference=reference,
        invoice=invoice,
        credited_cents=credited,
        paid_cents=already,
    )
    return PaymentPlan(
        invoice=invoice,
        amount_cents=amount_cents,
        reference=note_reference,
        owed_after_cents=max(owed - amount_cents, 0),
    )
