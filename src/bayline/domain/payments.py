"""Payments: the money that actually arrived, one receipt at a time.

A carrier rarely settles a detention invoice in one transfer. Each receipt is its
own row with its own date and the reference from the bank statement, so a
statement can show what landed and when, and an invoice only becomes paid once
the receipts plus any credit notes cover it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.invoicing import Invoice, charged, outstanding_cents
from bayline.domain.validation import optional_text
from bayline.errors import ConflictError, validation_failure
from bayline.money import format_usd, parse_cents

PAYABLE_STATUSES = ("issued", "paid")


@dataclass(frozen=True, slots=True)
class Payment:
    """One receipt against one invoice."""

    id: str
    facility_id: str
    invoice_id: str | None
    carrier_id: str
    amount_cents: int
    reference: str | None
    received_at: datetime
    created_at: datetime


def draft_payment(
    *,
    amount: object,
    reference: object,
    invoice: Invoice,
    credited_cents: int,
    paid_cents: int,
    written_off_cents: int = 0,
) -> tuple[int, str | None]:
    """Validate a receipt against what the invoice still has outstanding.

    What the site wrote off is not there to pay: a receipt for the full bill would leave the
    invoice settled and the statement closing below zero, which is the shape the money check
    names. The carrier's money for that part is money on account, not a payment of the bill.
    """

    if invoice.status not in PAYABLE_STATUSES:
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; only an issued invoice can be paid",
        )
    amount_cents = positive_cents(amount)
    outstanding = outstanding_cents(
        invoice,
        credited_cents=credited_cents,
        paid_cents=paid_cents,
        written_off_cents=written_off_cents,
    )
    if amount_cents > outstanding:
        raise ConflictError(
            f"invoice {invoice.number} has {format_usd(outstanding)} outstanding, so "
            f"{format_usd(amount_cents)} is more than it owes; record the money with "
            "`payment receive` and apply what the bill needs with `payment allocate`",
        )
    return amount_cents, optional_text(reference, "reference", max_length=120)


def positive_cents(amount: object) -> int:
    """A money amount that has to be more than nothing, in cents.

    Every command that takes money says the same two things about it: it must be
    a money value, and it must be more than zero. Written once here, because a
    receipt, an allocation and a credit are all asked the same question.
    """

    if isinstance(amount, int) and not isinstance(amount, bool):
        cents = amount
    elif isinstance(amount, str):
        cents = parse_cents(amount)
    else:
        raise validation_failure("amount", "must be a money value")
    if cents <= 0:
        raise validation_failure("amount", "must be more than zero")
    return cents


def draft_unallocation(
    *, amount: object, invoice: Invoice, payment: Payment, allocated_cents: int
) -> int:
    """Validate taking part of a receipt back off one invoice.

    Money applied to the wrong invoice has to come off it, and the two things that
    make that impossible are named here: an invoice that was taken back cannot
    receive money and cannot give it up either, and no more can come off than was
    put on.
    """

    if invoice.status == "void":
        raise ConflictError(
            f"invoice {invoice.number} is void; money cannot be taken off it",
        )
    amount_cents = positive_cents(amount)
    if amount_cents > allocated_cents:
        raise ConflictError(
            f"receipt {payment.id} has {allocated_cents} cents applied to invoice "
            f"{invoice.number}, so {amount_cents} cannot be taken off",
        )
    return amount_cents


def received_within(
    receipt: Payment, *, after: datetime | None = None, before: datetime | None = None
) -> bool:
    """Whether a receipt arrived inside a window of days, both ends inclusive.

    The day the money landed, not the day it was typed in: `payment receive --arrived`
    writes that day, and a carrier asking what it paid in March has to see the cheque
    that cleared on 31 March even when the office entered it in April. A window that
    is asked for backwards is refused where the command reads its arguments.
    """

    if after is not None and receipt.received_at < after:
        return False
    return not (before is not None and receipt.received_at > before)


def arrival(moment: datetime, received_at: datetime | None) -> datetime:
    """The day the money arrived, refusing one that has not arrived yet.

    A cheque that landed on Friday and is typed in on Monday belongs to Friday: the
    statement, the cash report and the aging report all read the arrival date. Money
    dated in the future would make a receipt exist before it exists, so it is refused.
    """

    if received_at is None:
        return moment
    if received_at > moment:
        raise ConflictError(
            f"a receipt cannot arrive on {received_at.isoformat()}, which has not happened yet",
        )
    return received_at


def unallocated_cents(payment: Payment, *, allocated_cents: int, refunded_cents: int = 0) -> int:
    """Money a receipt still holds because no invoice has been charged with it yet.

    A cheque is written for a round figure, not for the invoices it happens to
    cover, so what is left over is an ordinary state rather than an error. The
    remainder is the one rule every screen reads, so it is computed here and
    nowhere else. ``refunded_cents`` is money that came in on this receipt, reached
    no invoice, and went back out: it is no longer held, so it cannot be allocated.
    """

    return payment.amount_cents - allocated_cents - refunded_cents


def spread_plan(*, available_cents: int, owed: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """How much of a receipt goes to each invoice, oldest invoice first.

    A cheque is written for a round figure and the carrier pays the oldest bill
    first, so the plan walks the invoices in the order the carrier would and stops
    when the money runs out. Each invoice takes what it still owes or what is left,
    whichever is smaller; nothing is allocated twice and nothing is invented.
    """

    plan: list[tuple[str, int]] = []
    remaining = available_cents
    for invoice_id, owed_cents in owed:
        if remaining <= 0:
            break
        take = min(owed_cents, remaining)
        if take <= 0:
            continue
        plan.append((invoice_id, take))
        remaining -= take
    return plan


def settle_plan(*, owed_cents: int, receipts: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """How much of each receipt pays one invoice, oldest receipt first.

    The other direction of ``spread_plan``: a bill is settled from the money already
    on the account, oldest cheque first, because that is the money that has been
    waiting longest. Each receipt gives what it holds or what is still owed,
    whichever is smaller.
    """

    plan: list[tuple[str, int]] = []
    remaining = owed_cents
    for receipt_id, held_cents in receipts:
        if remaining <= 0:
            break
        take = min(held_cents, remaining)
        if take <= 0:
            continue
        plan.append((receipt_id, take))
        remaining -= take
    return plan


def draft_allocation(
    *,
    amount: object,
    invoice: Invoice,
    payment: Payment,
    credited_cents: int,
    paid_cents: int,
    allocated_cents: int,
    refunded_cents: int = 0,
    written_off_cents: int = 0,
) -> int:
    """Validate applying part of one receipt to one invoice, and return the cents.

    Five things are refused, because each of them would leave the books saying
    something that did not happen: paying an invoice that was taken back or never
    issued, paying another carrier's invoice with this receipt, paying another
    site's invoice with it, applying more than the invoice still owes, and applying
    more than the receipt still holds.
    """

    if not charged(invoice):
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; only an issued invoice can be paid",
        )
    if invoice.carrier_id != payment.carrier_id:
        raise ConflictError(
            f"invoice {invoice.number} belongs to carrier {invoice.carrier_id}, "
            f"and the receipt came from {payment.carrier_id}",
        )
    if invoice.facility_id != payment.facility_id:
        # Money received at one site does not pay another site's bill: the two
        # accounts are settled separately, and a cross-site allocation hides that.
        raise ConflictError(
            f"invoice {invoice.number} was billed at site {invoice.facility_id}, "
            f"and the receipt arrived at {payment.facility_id}",
        )
    amount_cents = positive_cents(amount)
    left_on_invoice = outstanding_cents(
        invoice,
        credited_cents=credited_cents,
        paid_cents=paid_cents,
        written_off_cents=written_off_cents,
    )
    if amount_cents > left_on_invoice:
        raise ConflictError(
            f"invoice {invoice.number} has {left_on_invoice} cents outstanding, "
            f"so {amount_cents} cannot be applied to it",
        )
    left_on_payment = unallocated_cents(
        payment, allocated_cents=allocated_cents, refunded_cents=refunded_cents
    )
    if amount_cents > left_on_payment:
        raise ConflictError(
            f"receipt {payment.id} has {left_on_payment} cents left to allocate, "
            f"so {amount_cents} cannot be applied",
        )
    return amount_cents
