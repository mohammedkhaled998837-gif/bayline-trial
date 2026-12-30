"""Credit note use cases: raise one against an invoice, then read them back."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.credits import (
    CreditNote,
    draft_credit,
    tax_share_cents,
)
from bayline.domain.days import day_text
from bayline.domain.invoicing import Invoice
from bayline.domain.invoicing import outstanding_cents as invoice_outstanding_cents
from bayline.domain.validation import require_text
from bayline.errors import ConflictError
from bayline.services.audit import record as record_audit
from bayline.services.billing import outstanding_for, reopen_if_owing, settle_and_record
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database

NUMBER_TEMPLATE = "CN-{code}-{year}-{sequence:05d}"


@dataclass(frozen=True, slots=True)
class CreditPlan:
    """What raising a credit note would leave owing, before the note exists.

    The amount is the one `draft_credit` would accept - the same call the write makes - and the
    tax part is the share the invoice carries, so a preview cannot quote a credit the command
    would refuse or a tax figure the note would not carry.
    """

    invoice: Invoice
    amount_cents: int
    tax_cents: int
    reason: str
    owed_after_cents: int
    reopens: bool


def plan_credit(
    database: Database, invoice_id: str, *, amount: object, reason: object
) -> CreditPlan:
    """Work out a credit note without writing it."""

    invoice = repositories.invoices.get(database, invoice_id)
    already = repositories.credit_notes.credited_total_cents(database, invoice_id)
    paid = repositories.payments.paid_total_cents(database, invoice_id)
    amount_cents, note_reason = draft_credit(
        amount=amount,
        reason=reason,
        invoice=invoice,
        already_credited_cents=already,
        paid_cents=paid,
        written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice.id),
    )
    owed = outstanding_for(database, invoice)
    return CreditPlan(
        invoice=invoice,
        amount_cents=amount_cents,
        tax_cents=tax_share_cents(invoice, amount_cents),
        reason=note_reason,
        owed_after_cents=max(owed - amount_cents, 0),
        reopens=invoice.status == "paid" and owed - amount_cents > 0,
    )


def issue_credit_note(
    database: Database,
    invoice_id: str,
    *,
    amount: object,
    reason: object,
    actor: object,
    moment: datetime | None = None,
) -> CreditNote:
    """Reduce an issued invoice by an amount the invoice can still absorb."""

    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        already = repositories.credit_notes.credited_total_cents(database, invoice_id)
        paid = repositories.payments.paid_total_cents(database, invoice_id)
        amount_cents, note_reason = draft_credit(
            amount=amount,
            reason=reason,
            invoice=invoice,
            already_credited_cents=already,
            paid_cents=paid,
            written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice.id),
        )
        facility = repositories.facilities.get(database, invoice.facility_id)
        sequence = repositories.credit_notes.next_sequence(
            database, invoice.facility_id, occurred_at.year
        )
        number = NUMBER_TEMPLATE.format(
            code=facility.code, year=occurred_at.year, sequence=sequence
        )
        note = repositories.credit_notes.insert(
            database,
            facility_id=invoice.facility_id,
            invoice_id=invoice.id,
            carrier_id=invoice.carrier_id,
            number=number,
            amount_cents=amount_cents,
            tax_cents=tax_share_cents(invoice, amount_cents),
            reason=note_reason,
            moment=occurred_at,
        )
        settle_and_record(
            database,
            invoice,
            actor=actor,
            action="credit.issue",
            detail={
                "number": note.number,
                "amount_cents": note.amount_cents,
                "reason": note.reason,
                "credited_before_cents": already,
                "paid_before_cents": paid,
            },
            moment=occurred_at,
        )
    return note


@dataclass(frozen=True)
class CreditReversal:
    """What taking back one credit note does, worked out before anything moves.

    The preview the command prints and the write itself are built from this one
    reading, so a dry run cannot promise a reopening the write refuses, and it
    cannot miss one the write performs.
    """

    note: CreditNote
    reason: str
    invoice: Invoice
    owed_after_cents: int
    reopens: bool


def plan_credit_reversal(
    database: Database,
    note_id: str,
    *,
    reason: object,
) -> CreditReversal:
    """Read one note and its invoice, and say what reversing it would leave owing.

    Nothing is written. The refunds sent back against the invoice are taken off
    the receipts, the rule ``reopen_if_owing`` follows, and the note's own amount
    comes off the credits, because that is the credit the reversal removes.
    """

    note = repositories.credit_notes.get(database, note_id)
    if note.reversed_at is not None:
        zone = repositories.facilities.get(database, note.facility_id).timezone
        raise ConflictError(
            f"credit note {note.number} was already reversed on {day_text(note.reversed_at, zone)}",
        )
    note_reason = require_text(reason, "reason", max_length=200)
    invoice = repositories.invoices.get(database, note.invoice_id)
    credited = repositories.credit_notes.credited_total_cents(database, invoice.id)
    received = repositories.payments.paid_total_cents(database, invoice.id)
    refunded = repositories.refunds.refunded_total_cents(database, invoice.id)
    owed = invoice_outstanding_cents(
        invoice,
        credited_cents=max(0, credited - note.amount_cents),
        paid_cents=received - refunded,
    )
    return CreditReversal(
        note=note,
        reason=note_reason,
        invoice=invoice,
        owed_after_cents=owed,
        reopens=invoice.status == "paid" and owed > 0,
    )


def reverse_credit_note(
    database: Database,
    note_id: str,
    *,
    reason: object,
    actor: object,
    moment: datetime | None = None,
) -> CreditNote:
    """Take back a credit note that was raised in error.

    The row and its number stay, because the carrier may already hold the
    document. What changes is that the invoice owes the money again, and an
    invoice that had been closed by the credit goes back to issued.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        plan = plan_credit_reversal(database, note_id, reason=reason)
        repositories.credit_notes.reverse(database, plan.note.id, moment=occurred_at)
        invoice = reopen_if_owing(database, plan.invoice, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="credit.reverse",
            entity_type="invoice",
            entity_id=invoice.id,
            detail={
                "number": plan.note.number,
                "amount_cents": plan.note.amount_cents,
                "reason": plan.reason,
                "reopened": invoice.status == "issued",
            },
            occurred_at=occurred_at,
        )
    return repositories.credit_notes.get(database, note_id)


def _carrier_of(database: Database, note: CreditNote) -> str:
    """The carrier a credit note belongs to, through the invoice it reduces."""

    return repositories.invoices.get(database, note.invoice_id).carrier_id


def credits_for_invoice(database: Database, invoice_id: str) -> list[CreditNote]:
    """Every credit note raised against one invoice."""

    repositories.invoices.get(database, invoice_id)
    return repositories.credit_notes.list_for_invoice(database, invoice_id)
