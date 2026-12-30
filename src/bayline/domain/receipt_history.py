"""One receipt's story: what arrived, what it paid, and what went back.

A carrier disputing a cheque asks a narrower question than the statement answers:
what happened to this one payment. The entries carry the remainder after each step,
so the last line is what the receipt still holds.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.payments import Payment
from bayline.domain.refunds import Refund

RECEIVED = "received"
APPLIED = "applied"
SENT_BACK = "sent back"
# At one instant the money arrives before it is spent, and it is sent back last:
# a refund of money that also paid a bill happened after the bill was paid.
ORDER = {RECEIVED: 0, APPLIED: 1, SENT_BACK: 2}


@dataclass(frozen=True, slots=True)
class ReceiptEntry:
    """One thing that happened to a receipt, with what it still held afterwards."""

    occurred_at: datetime
    kind: str
    reference: str
    amount_cents: int
    held_cents: int


def receipt_history(
    *,
    receipt: Payment,
    allocations: list[tuple[datetime, str, int]],
    refunds: list[Refund],
) -> list[ReceiptEntry]:
    """Walk one receipt from the day it arrived to what it holds now.

    The remainder is the receipt less what it paid and less what went back, in the
    order it happened, and it never goes below zero: a row that would take it there
    is money the site never held.
    """

    movements: list[tuple[datetime, str, str, int]] = [
        (receipt.received_at, RECEIVED, receipt.reference or receipt.id, receipt.amount_cents)
    ]
    movements.extend(
        (occurred_at, APPLIED, invoice_id, -amount_cents)
        for occurred_at, invoice_id, amount_cents in allocations
    )
    movements.extend(
        (refund.refunded_at, SENT_BACK, refund.reason, -refund.amount_cents) for refund in refunds
    )
    movements.sort(key=lambda movement: (movement[0], ORDER[movement[1]]))
    held = 0
    entries: list[ReceiptEntry] = []
    for occurred_at, kind, reference, amount_cents in movements:
        held = max(0, held + amount_cents)
        entries.append(
            ReceiptEntry(
                occurred_at=occurred_at,
                kind=kind,
                reference=reference,
                amount_cents=amount_cents,
                held_cents=held,
            )
        )
    return entries
