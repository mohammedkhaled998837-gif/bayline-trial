"""Money a site has given up on: the debt it stops carrying.

A receivable that will never be paid is not a credit note (nothing was given back to the
carrier) and not a refund (no money left the account). It is a decision the site records:
this amount is written off, on this day, for this reason. The invoice keeps its total, the
balance falls by what was written off, and the report about the month shows the loss where
it belongs instead of leaving the debt ageing for ever.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.invoicing import Invoice, charged, outstanding_cents
from bayline.domain.payments import positive_cents
from bayline.errors import ConflictError, validation_failure


@dataclass(frozen=True, slots=True)
class WriteOff:
    """One amount a site stopped carrying, against one invoice."""

    id: str
    facility_id: str
    invoice_id: str
    carrier_id: str
    amount_cents: int
    reason: str
    written_at: datetime
    created_at: datetime
    reversed_at: datetime | None = None


def draft_write_off(
    *,
    amount: object,
    reason: object,
    invoice: Invoice,
    credited_cents: int,
    paid_cents: int,
    refunded_cents: int,
    written_off_cents: int = 0,
) -> tuple[int, str]:
    """Check one write-off against the invoice it would clear, and answer what to store.

    Only an invoice that was charged can be written off: a draft was never billed and a void
    bill was taken back, so neither carries a receivable. The amount cannot pass what the
    invoice still owes - writing off more than is owed would invent a loss the site never
    had - and it is a positive number, because a write-off of nothing is not a decision.
    """

    if not charged(invoice):
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; only an issued invoice can be "
            "written off",
        )
    cents = positive_cents(amount)
    owed = outstanding_cents(
        invoice,
        credited_cents=credited_cents,
        paid_cents=paid_cents - refunded_cents,
        written_off_cents=written_off_cents,
    )
    if cents > owed:
        raise ConflictError(
            f"invoice {invoice.number} has {owed} cents left to write off, so {cents} "
            "cannot be written off",
        )
    return cents, _reason_text(reason)


def _reason_text(reason: object) -> str:
    """The reason as it will be stored: text, and not nothing."""

    text = str(reason).strip() if reason is not None else ""
    if not text:
        raise validation_failure("reason", "must say why the money is not coming")
    if len(text) > 200:
        raise validation_failure("reason", "must be 200 characters or fewer")
    return text


def draft_reversal(write_off: WriteOff, *, reason: object) -> str:
    """Check that a write-off can be taken back, and answer the reason to store.

    A row can only be reversed once, and it must say why: the books keep both the decision
    and the correction, so a second reversal would be two corrections of one fact.
    """

    if write_off.reversed_at is not None:
        raise ConflictError(
            f"write-off {write_off.id} was already reversed on "
            f"{write_off.reversed_at.date().isoformat()}",
        )
    return _reason_text(reason)
