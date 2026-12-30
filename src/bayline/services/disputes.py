"""Dispute use cases."""

from __future__ import annotations

from datetime import datetime

from bayline.domain.credits import CREDITABLE_STATUSES, tax_left_cents
from bayline.domain.disputes import (
    Dispute,
    accept,
    draft_dispute,
    reject,
    withdraw,
)
from bayline.domain.invoicing import (
    Invoice,
    InvoiceLine,
    InvoiceLineDraft,
    subtotal_after_credit,
    total_of,
)
from bayline.errors import ConflictError, validation_failure
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.store import repositories
from bayline.store.db import Database


def open_dispute(
    database: Database,
    *,
    invoice_id: str,
    reason: object,
    invoice_line_id: str | None = None,
    actor: object,
    moment: datetime | None = None,
) -> Dispute:
    """Record a carrier's objection to an invoice or one of its lines."""

    draft = draft_dispute(invoice_id=invoice_id, invoice_line_id=invoice_line_id, reason=reason)
    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        if invoice.status == "void":
            raise ConflictError(f"invoice {invoice.number} is void and cannot be disputed")
        contested = invoice.subtotal_cents
        if invoice_line_id is not None:
            line = _find_line(invoice.lines, invoice_line_id)
            contested = line.amount_cents
        dispute = repositories.disputes.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="dispute.open",
            entity_type="dispute",
            entity_id=dispute.id,
            detail={
                "invoice_id": invoice_id,
                "invoice_line_id": invoice_line_id,
                "contested_cents": contested,
            },
            occurred_at=occurred_at,
        )
    return dispute


def accept_dispute(
    database: Database,
    dispute_id: str,
    *,
    credit_cents: int,
    note: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Dispute:
    """Accept a dispute and credit the carrier, never more than was contested."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.disputes.get(database, dispute_id)
        contested = _contested_cents(database, current)
        if credit_cents > contested:
            raise validation_failure(
                "credit_cents",
                f"must not exceed the contested amount of {contested} cents",
            )
        resolved = accept(current, credit_cents=credit_cents, note=note, moment=occurred_at)
        saved = repositories.disputes.save(database, resolved)
        if credit_cents > 0:
            _apply_credit(
                database,
                current,
                credit_cents=credit_cents,
                actor=actor,
                moment=occurred_at,
            )
        record_audit(
            database,
            actor=actor,
            action="dispute.accept",
            entity_type="dispute",
            entity_id=saved.id,
            detail={"credit_cents": credit_cents, "contested_cents": contested},
            occurred_at=occurred_at,
        )
    return saved


def reject_dispute(
    database: Database,
    dispute_id: str,
    *,
    note: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Dispute:
    """Reject a dispute, recording why the charge stands."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.disputes.get(database, dispute_id)
        resolved = reject(current, note=note, moment=occurred_at)
        saved = repositories.disputes.save(database, resolved)
        record_audit(
            database,
            actor=actor,
            action="dispute.reject",
            entity_type="dispute",
            entity_id=saved.id,
            detail={"note": saved.resolution_note},
            occurred_at=occurred_at,
        )
    return saved


def withdraw_dispute(
    database: Database, dispute_id: str, *, actor: object, moment: datetime | None = None
) -> Dispute:
    """Record that the carrier withdrew its dispute."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.disputes.get(database, dispute_id)
        resolved = withdraw(current, moment=occurred_at)
        saved = repositories.disputes.save(database, resolved)
        record_audit(
            database,
            actor=actor,
            action="dispute.withdraw",
            entity_type="dispute",
            entity_id=saved.id,
            detail={},
            occurred_at=occurred_at,
        )
    return saved


def list_disputes(database: Database, invoice_id: str) -> list[Dispute]:
    """Every dispute raised against one invoice."""

    return repositories.disputes.list_for_invoice(database, invoice_id)


def list_open_disputes(
    database: Database, *, carrier_id: str | None = None, facility_id: str | None = None
) -> list[Dispute]:
    """Every dispute still waiting for an answer, or one account's, or one site's.

    ``carrier_id`` narrows the list to disputes on that carrier's invoices, which
    is what a call about one account is about; ``facility_id`` narrows it to the
    invoices one site raised, which is what a morning's work at that site is.
    """

    disputes = repositories.disputes.list_open(database)
    if carrier_id is None and facility_id is None:
        return disputes
    invoices = {dispute.invoice_id: _invoice(database, dispute) for dispute in disputes}
    return [
        dispute
        for dispute in disputes
        if (carrier_id is None or invoices[dispute.invoice_id].carrier_id == carrier_id)
        and (facility_id is None or invoices[dispute.invoice_id].facility_id == facility_id)
    ]


def _invoice(database: Database, dispute: Dispute) -> Invoice:
    return repositories.invoices.get(database, dispute.invoice_id)


def _apply_credit(
    database: Database, dispute: Dispute, *, credit_cents: int, actor: object, moment: datetime
) -> None:
    """Make the money the carrier owes drop, by the route the invoice allows.

    A draft invoice can still be edited, so the credit becomes a line on it. An
    invoice that has already gone out is a document the carrier holds, so the
    credit becomes a credit note against it instead of a quiet edit.
    """

    invoice = repositories.invoices.get(database, dispute.invoice_id)
    if invoice.status in CREDITABLE_STATUSES:
        issue_credit_note(
            database,
            invoice.id,
            amount=credit_cents,
            reason=f"dispute {dispute.id} accepted",
            actor=actor,
            moment=moment,
        )
        return
    # A void invoice cannot carry a live dispute, so a draft is what is left.
    subtotal = subtotal_after_credit(invoice, credit_cents)
    line = InvoiceLineDraft(
        appointment_id=None,
        kind="credit",
        description=f"Credit for dispute {dispute.id}",
        quantity_minutes=0,
        unit_rate_cents=0,
        amount_cents=-credit_cents,
    )
    position = repositories.invoice_lines.next_line_position(database, invoice.id)
    repositories.invoice_lines.append_line(database, invoice.id, line, position=position)
    tax = tax_left_cents(invoice, subtotal)
    repositories.invoice_lines.update_totals(
        database,
        invoice.id,
        subtotal_cents=subtotal,
        tax_cents=tax,
        total_cents=total_of(subtotal, tax),
        moment=moment,
    )


def _find_line(lines: tuple[InvoiceLine, ...], line_id: str) -> InvoiceLine:
    for line in lines:
        if line.id == line_id:
            return line
    raise ConflictError(f"line {line_id} does not belong to this invoice")


def _contested_cents(database: Database, dispute: Dispute) -> int:
    invoice = repositories.invoices.get(database, dispute.invoice_id)
    if dispute.invoice_line_id is None:
        return invoice.subtotal_cents
    for line in invoice.lines:
        if line.id == dispute.invoice_line_id:
            return line.amount_cents
    raise ConflictError(f"line {dispute.invoice_line_id} is no longer on the invoice")
