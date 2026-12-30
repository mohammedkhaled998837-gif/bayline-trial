"""Refunds: money going back out to a carrier.

A credit note reduces what was billed, so it changes what is owed. A refund
returns money that actually arrived, so it changes what has been received. The
two are different facts and a carrier reads them as different lines on its
statement, which is why a refund is its own row rather than a negative receipt.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.invoicing import Invoice, outstanding_cents
from bayline.domain.payments import positive_cents
from bayline.domain.validation import require_text
from bayline.errors import ConflictError


@dataclass(frozen=True, slots=True)
class Refund:
    """One amount sent back to a carrier.

    ``payment_id`` is set when the money went back from a receipt's money on
    account rather than from what an invoice received; the invoice named is then
    the one the receipt arrived against, and its balance does not change.
    """

    id: str
    facility_id: str
    invoice_id: str | None
    carrier_id: str
    amount_cents: int
    reason: str
    refunded_at: datetime
    created_at: datetime
    payment_id: str | None = None


def sent_back_on(moment: datetime, refunded_at: datetime | None) -> datetime:
    """The day the money went back, refusing one that has not happened yet.

    A transfer that left the account on Friday and is recorded on Monday belongs to
    Friday: the statement, the cash report and the reconciliation read that date. A
    refund dated in the future would take money out before it left.
    """

    if refunded_at is None:
        return moment
    if refunded_at > moment:
        raise ConflictError(
            f"a refund cannot be dated {refunded_at.isoformat()}, which has not happened yet",
        )
    return refunded_at


def refundable_cents(*, paid_cents: int, refunded_cents: int) -> int:
    """How much of the money received on an invoice can still go back.

    Never more than arrived, and never the same money twice: what was already
    refunded comes off first. This is the only place the ceiling is written.
    """

    return max(0, paid_cents - refunded_cents)


def refundable_from_receipt(*, amount_cents: int, allocated_cents: int, refunded_cents: int) -> int:
    """How much of a receipt's money on account can still go back.

    What is left of the receipt after the invoices it paid and after anything
    already sent back: money cannot go back twice, and money that reached an
    invoice is refunded through that invoice.
    """

    return max(0, amount_cents - allocated_cents - refunded_cents)


def draft_receipt_refund(
    *,
    amount: object,
    reason: object,
    receipt_amount_cents: int,
    allocated_cents: int,
    refunded_cents: int,
) -> tuple[int, str]:
    """Validate sending back money that arrived on a receipt and reached no invoice."""

    amount_cents = positive_cents(amount)
    ceiling = refundable_from_receipt(
        amount_cents=receipt_amount_cents,
        allocated_cents=allocated_cents,
        refunded_cents=refunded_cents,
    )
    if amount_cents > ceiling:
        raise ConflictError(
            f"the receipt holds {ceiling} cents that reached no invoice, "
            f"so {amount_cents} cannot be sent back",
        )
    return amount_cents, require_text(reason, "reason", max_length=200)


def draft_refund(
    *,
    amount: object,
    reason: object,
    invoice: Invoice,
    credited_cents: int,
    paid_cents: int,
    refunded_cents: int,
) -> tuple[int, str]:
    """Validate a refund against the money the invoice actually holds."""

    if invoice.status not in ("issued", "paid"):
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; only an issued invoice can be refunded",
        )
    amount_cents = positive_cents(amount)
    ceiling = refundable_cents(paid_cents=paid_cents, refunded_cents=refunded_cents)
    if amount_cents > ceiling:
        raise ConflictError(
            f"invoice {invoice.number} has {ceiling} cents left to refund, "
            f"so {amount_cents} cannot be sent back",
        )
    return amount_cents, require_text(reason, "reason", max_length=200)


def balance_after_refund(
    invoice: Invoice, *, credited_cents: int, paid_cents: int, refunded_cents: int
) -> int:
    """What the carrier owes once the money that went back is taken off the receipts."""

    return outstanding_cents(
        invoice, credited_cents=credited_cents, paid_cents=paid_cents - refunded_cents
    )
