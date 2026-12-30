"""One invoice's money trail: everything that changed what it owes, in order.

An operator answering a carrier's question reads the statement for the account,
but the question is usually about one invoice: why is this one still open, who
credited it, what came in against it, what went back. The statement cannot
answer that because a receipt can settle several invoices at once.

Every entry carries the balance after it, so the last line is the answer and the
lines before it say how the answer was reached.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.credits import CreditNote
from bayline.domain.invoicing import Invoice
from bayline.domain.refunds import Refund
from bayline.domain.write_offs import WriteOff

ISSUED = "issued"
CREDIT = "credit"
CREDIT_REVERSED = "credit-reversed"
WRITE_OFF = "write-off"
WRITE_OFF_REVERSED = "write-off-reversed"
RECEIPT = "receipt"
REFUND = "refund"
VOID = "void"

# At one instant the invoice comes first, then what reduced it, then what went
# back out, then the money that arrived: the same order the statement uses.
ORDER = {
    ISSUED: 0,
    CREDIT: 1,
    CREDIT_REVERSED: 2,
    WRITE_OFF: 3,
    WRITE_OFF_REVERSED: 4,
    REFUND: 5,
    RECEIPT: 6,
    VOID: 7,
}


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """One movement on one invoice, with what it owed afterwards."""

    occurred_at: datetime
    kind: str
    reference: str
    amount_cents: int
    balance_cents: int


def _movements(
    invoice: Invoice,
    notes: list[CreditNote],
    applied: list[tuple[datetime, str, int]],
    refunds: list[Refund],
    write_offs: list[WriteOff] | None = None,
) -> list[tuple[datetime, str, str, int]]:
    """Every dated movement on the invoice, before the balances are run."""

    movements: list[tuple[datetime, str, str, int]] = []
    if invoice.issued_at is not None:
        movements.append((invoice.issued_at, ISSUED, invoice.number, invoice.total_cents))
    for note in notes:
        movements.append((note.created_at, CREDIT, note.number, -note.amount_cents))
        if note.reversed_at is not None:
            movements.append((note.reversed_at, CREDIT_REVERSED, note.number, note.amount_cents))
    for occurred_at, reference, amount_cents in applied:
        movements.append((occurred_at, RECEIPT, reference, -amount_cents))
    for write_off in write_offs or []:
        # A debt the site stopped carrying: it takes the balance down the way a credit does,
        # and the trail has to say so or the last line cannot be reached from the first.
        movements.append(
            (write_off.written_at, WRITE_OFF, write_off.reason, -write_off.amount_cents)
        )
        if write_off.reversed_at is not None:
            movements.append(
                (
                    write_off.reversed_at,
                    WRITE_OFF_REVERSED,
                    write_off.reason,
                    write_off.amount_cents,
                )
            )
    for refund in refunds:
        movements.append((refund.refunded_at, REFUND, refund.id, refund.amount_cents))
    if invoice.status == VOID:
        movements.append((invoice.updated_at, VOID, invoice.number, -invoice.total_cents))
    movements.sort(key=lambda movement: (movement[0], ORDER[movement[1]], movement[2]))
    return movements


def invoice_history(
    *,
    invoice: Invoice,
    notes: list[CreditNote],
    applied: list[tuple[datetime, str, int]],
    refunds: list[Refund],
    write_offs: list[WriteOff] | None = None,
) -> list[HistoryEntry]:
    """Everything that changed what one invoice owes, with the balance after each."""

    balance = 0
    entries: list[HistoryEntry] = []
    for occurred_at, kind, reference, amount_cents in _movements(
        invoice, notes, applied, refunds, write_offs
    ):
        balance += amount_cents
        entries.append(
            HistoryEntry(
                occurred_at=occurred_at,
                kind=kind,
                reference=reference,
                amount_cents=amount_cents,
                balance_cents=balance,
            )
        )
    return entries
