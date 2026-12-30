"""A carrier's account statement: what was billed, what came back, what was paid.

The statement is the document an operator sends when a carrier asks "why do we
owe this?". It is built from three facts the product already keeps: an invoice
that was issued, a credit note that reduced it, and the moment a payment landed.
Each line carries the balance after it, so the last line is the answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.carriers import credit_room
from bayline.domain.credits import CreditNote
from bayline.domain.invoicing import Invoice
from bayline.domain.payments import Payment
from bayline.domain.refunds import Refund
from bayline.domain.write_offs import WriteOff

INVOICE = "invoice"
CREDIT = "credit"
WRITE_OFF = "write-off"
WRITE_OFF_REVERSED = "write-off-reversed"
PAYMENT = "payment"
REFUND = "refund"
REVERSAL = "reversal"
VOID = "void"
# At one instant the invoice comes first, then what reduced it, then the money,
# and a void last: it takes back the charge the same moment it was raised.
ORDER = {
    INVOICE: 0,
    CREDIT: 1,
    WRITE_OFF: 2,
    WRITE_OFF_REVERSED: 3,
    REFUND: 4,
    PAYMENT: 5,
    REVERSAL: 6,
}


@dataclass(frozen=True, slots=True)
class StatementLine:
    """One movement on a carrier's account, with the balance after it."""

    occurred_at: datetime
    kind: str
    reference: str
    invoice_id: str
    amount_cents: int
    balance_cents: int


@dataclass(frozen=True, slots=True)
class MemoLine:
    """Money that arrived and was not against any invoice.

    It is printed so the carrier can find its cheque on the page, and it is kept out
    of the balance because nothing was charged with it.
    """

    occurred_at: datetime
    reference: str
    amount_cents: int


@dataclass(frozen=True, slots=True)
class Statement:
    """A period of a carrier's account, opening balance first."""

    carrier_id: str
    opening_balance_cents: int
    lines: tuple[StatementLine, ...]
    # Money the carrier has paid that no invoice has been charged with. It is not
    # part of the balance, because the balance answers what the carrier owes; it is
    # carried beside it so a call about the account reconciles in one look.
    on_account_cents: int = 0
    memos: tuple[MemoLine, ...] = ()
    # The ceiling the account was given, when it has one. The statement is the whole account
    # over a period, so the balance it closes on is the figure the limit is measured against:
    # the carrier reads what it owes and what room is left in the same document.
    limit_cents: int = 0

    @property
    def closing_balance_cents(self) -> int:
        """What the carrier owes at the end of the period."""

        return self.lines[-1].balance_cents if self.lines else self.opening_balance_cents

    @property
    def credit_room_cents(self) -> int | None:
        """What the account could still owe, or ``None`` when no limit was set."""

        return credit_room(self.limit_cents, self.closing_balance_cents)

    @property
    def over_limit(self) -> bool:
        """Whether the account closes past what the site agreed to carry."""

        room = self.credit_room_cents
        return room is not None and room < 0


def _movements(
    invoices: list[Invoice],
    notes: list[CreditNote],
    receipts: list[Payment],
    refunds: list[Refund],
    write_offs: list[WriteOff] | None = None,
) -> list[tuple[datetime, str, str, str, int]]:
    """Every dated movement, before the period is applied."""

    movements: list[tuple[datetime, str, str, str, int]] = []
    for invoice in invoices:
        if invoice.issued_at is not None:
            movements.append(
                (invoice.issued_at, INVOICE, invoice.number, invoice.id, invoice.total_cents)
            )
        if invoice.status == VOID:
            movements.append(
                (invoice.updated_at, REVERSAL, invoice.number, invoice.id, -invoice.total_cents)
            )
            # The credits went with the charge they reduced, so they come back too.
            for note in notes:
                if note.invoice_id == invoice.id:
                    movements.append(
                        (invoice.updated_at, REVERSAL, note.number, invoice.id, note.amount_cents)
                    )
    movements.extend(_write_off_movements(write_offs or []))
    for receipt in receipts:
        movements.append(
            (
                receipt.received_at,
                PAYMENT,
                receipt.reference or receipt.id,
                receipt.invoice_id or "",
                -receipt.amount_cents,
            )
        )
    for note in notes:
        movements.append(
            (note.created_at, CREDIT, note.number, note.invoice_id, -note.amount_cents)
        )
        if note.reversed_at is not None:
            # Taken back: the carrier saw the note, so the page shows it and the
            # reversal beside it rather than pretending it was never written.
            movements.append(
                (note.reversed_at, REVERSAL, note.number, note.invoice_id, note.amount_cents)
            )
    for refund in refunds:
        # Money that went back out is owed again, so it raises the balance.
        movements.append(
            (
                refund.refunded_at,
                REFUND,
                refund.id,
                refund.invoice_id or "",
                refund.amount_cents,
            )
        )
    movements.sort(key=lambda movement: (movement[0], ORDER[movement[1]], movement[2]))
    return movements


def build_statement(
    *,
    carrier_id: str,
    invoices: list[Invoice],
    notes: list[CreditNote],
    receipts: list[Payment],
    refunds: list[Refund],
    start: datetime,
    end: datetime,
    on_account_cents: int = 0,
    held: list[Payment] | None = None,
    write_offs: list[WriteOff] | None = None,
    limit_cents: int = 0,
) -> Statement:
    """Every movement in ``[start, end)``, with what happened before it as the opening."""

    opening = 0
    lines: list[StatementLine] = []
    balance = 0
    for occurred_at, kind, reference, invoice_id, amount in _movements(
        invoices, notes, receipts, refunds, write_offs
    ):
        if occurred_at < start:
            opening += amount
            balance = opening
            continue
        if occurred_at >= end:
            continue
        balance += amount
        lines.append(
            StatementLine(
                occurred_at=occurred_at,
                kind=kind,
                reference=reference,
                invoice_id=invoice_id,
                amount_cents=amount,
                balance_cents=balance,
            )
        )
    memos = tuple(
        MemoLine(
            occurred_at=receipt.received_at,
            reference=receipt.reference or receipt.id,
            amount_cents=receipt.amount_cents,
        )
        for receipt in sorted(held or [], key=lambda receipt: (receipt.received_at, receipt.id))
        if start <= receipt.received_at < end
    )
    return Statement(
        carrier_id=carrier_id,
        opening_balance_cents=opening,
        lines=tuple(lines),
        on_account_cents=on_account_cents,
        memos=memos,
        limit_cents=limit_cents,
    )


def _write_off_movements(
    write_offs: list[WriteOff],
) -> list[tuple[datetime, str, str, str, int]]:
    """A write-off and, when it was taken back, the day the debt came alive again."""

    movements: list[tuple[datetime, str, str, str, int]] = []
    for write_off in write_offs:
        # A debt the site stopped carrying: it comes off the balance the same way a credit
        # does, because the statement is what the carrier owes and this is not owed any more.
        movements.append(
            (
                write_off.written_at,
                WRITE_OFF,
                write_off.reason,
                write_off.invoice_id,
                -write_off.amount_cents,
            )
        )
        if write_off.reversed_at is not None:
            # The debt came back: the balance the carrier owes has to rise on the day the
            # site took the write-off back, or the statement closes short for ever.
            movements.append(
                (
                    write_off.reversed_at,
                    WRITE_OFF_REVERSED,
                    write_off.reason,
                    write_off.invoice_id,
                    write_off.amount_cents,
                )
            )
    return movements
