"""What one payment settled, as the advice that goes back to the carrier.

A receipt is the warehouse's own record. The carrier's accounts payable keeps a
different one: this cheque, these invoices, this much against each, and what is
left over. The remittance is that second record, built from the allocations
already stored, so the advice and the books cannot disagree about which invoice a
payment touched.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.payments import Payment
from bayline.errors import ValidationError


@dataclass(frozen=True, slots=True)
class RemittanceLine:
    """One invoice this payment was applied to."""

    number: str
    invoice_total_cents: int
    applied_cents: int
    still_owed_cents: int


@dataclass(frozen=True, slots=True)
class Remittance:
    """One payment, the invoices it settled, and the part of it nothing used."""

    payment_id: str
    reference: str
    received_at: datetime
    amount_cents: int
    lines: tuple[RemittanceLine, ...]
    unapplied_cents: int

    @property
    def applied_cents(self) -> int:
        """How much of the payment went onto invoices."""

        return sum(line.applied_cents for line in self.lines)


def remittance(
    *,
    receipt: Payment,
    lines: list[RemittanceLine],
    unapplied_cents: int,
) -> Remittance:
    """Build the advice, refusing one whose parts do not add up to the cheque.

    The advice is what a carrier files against the payment, so a total that does
    not match the money that arrived is worse than no advice at all. Applied plus
    unapplied has to equal the receipt, and a negative part is a bookkeeping fault
    rather than a rounding difference.
    """

    applied = sum(line.applied_cents for line in lines)
    if unapplied_cents < 0:
        raise ValidationError("remittance: money left over cannot be negative")
    if any(line.applied_cents < 0 for line in lines):
        raise ValidationError("remittance: an invoice cannot be settled by a negative amount")
    if applied + unapplied_cents != receipt.amount_cents:
        raise ValidationError(
            "remittance: the invoices settled and the money left over "
            f"add up to {applied + unapplied_cents}, not the {receipt.amount_cents} received"
        )
    return Remittance(
        payment_id=receipt.id,
        reference=receipt.reference or receipt.id,
        received_at=receipt.received_at,
        amount_cents=receipt.amount_cents,
        lines=tuple(sorted(lines, key=lambda line: line.number)),
        unapplied_cents=unapplied_cents,
    )
