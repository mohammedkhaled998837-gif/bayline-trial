"""Writing off a receivable: the use case behind the rule.

The rule lives in ``domain.write_offs``; this module finds the figures it needs, stores the
row and records the decision in the audit trail. The invoice keeps its number, its total and
its status: a written-off bill was still billed, and closing it as paid would tell the aging
report a lie about money that never arrived.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.write_offs import WriteOff, draft_reversal, draft_write_off
from bayline.services.audit import record as record_audit
from bayline.services.billing import reopen_if_owing
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def write_off_invoice(
    database: Database,
    invoice_id: str,
    *,
    amount: object,
    reason: object,
    written_at: datetime | None = None,
    actor: object,
    moment: datetime | None = None,
) -> WriteOff:
    """Stop carrying part of what an invoice still owes, and record why."""

    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        amount_cents, note_reason = draft_write_off(
            amount=amount,
            reason=reason,
            invoice=invoice,
            credited_cents=repositories.credit_notes.credited_total_cents(database, invoice_id),
            paid_cents=repositories.payments.paid_total_cents(database, invoice_id),
            refunded_cents=repositories.refunds.refunded_total_cents(database, invoice_id),
            written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice_id),
        )
        write_off = repositories.write_offs.insert(
            database,
            facility_id=invoice.facility_id,
            invoice_id=invoice.id,
            carrier_id=invoice.carrier_id,
            amount_cents=amount_cents,
            reason=note_reason,
            written_at=written_at or occurred_at,
            moment=occurred_at,
        )
        record_audit(
            database,
            actor=actor,
            action="invoice.write_off",
            entity_type="invoice",
            entity_id=invoice.id,
            detail={
                "number": invoice.number,
                "write_off": write_off.id,
                "amount_cents": amount_cents,
                "reason": note_reason,
            },
            occurred_at=occurred_at,
        )
    return write_off


def write_offs_for_invoice(database: Database, invoice_id: str) -> list[WriteOff]:
    """Every amount written off one invoice, oldest first."""

    return repositories.write_offs.list_for_invoice(database, invoice_id)


def written_off_cents(database: Database, invoice_id: str) -> int:
    """How much of one invoice the site has stopped carrying."""

    return repositories.write_offs.written_off_total_cents(database, invoice_id)


def reverse_write_off(
    database: Database,
    write_off_id: str,
    *,
    reason: object,
    actor: object,
    moment: datetime | None = None,
) -> WriteOff:
    """Take a write-off back: the debt is owed again from this moment on."""

    occurred_at = moment or utc_now()
    with database.transaction():
        write_off = repositories.write_offs.get(database, write_off_id)
        note_reason = draft_reversal(write_off, reason=reason)
        reversed_row = repositories.write_offs.reverse(database, write_off_id, moment=occurred_at)
        # The invoice may have been settled on the balance the write-off left. Putting the
        # debt back means it owes again, and an invoice left at paid is money owed that no
        # report can see.
        reopen_if_owing(
            database,
            repositories.invoices.get(database, write_off.invoice_id),
            moment=occurred_at,
        )
        record_audit(
            database,
            actor=actor,
            action="invoice.write_off_reversed",
            entity_type="invoice",
            entity_id=write_off.invoice_id,
            detail={
                "write_off": write_off_id,
                "amount_cents": write_off.amount_cents,
                "reason": note_reason,
            },
            occurred_at=occurred_at,
        )
    return reversed_row
