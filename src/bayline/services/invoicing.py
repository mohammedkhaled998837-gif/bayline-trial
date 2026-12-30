"""Invoicing use cases: turning finished visits into a carrier bill."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.carriers import over_the_limit
from bayline.domain.invoicing import Invoice, transition
from bayline.domain.invoicing_terms import due_within, term_days
from bayline.domain.invoicing_void import (
    VoidPreview,
    void_blocked,
)
from bayline.errors import ConflictError
from bayline.services import invoice_planning
from bayline.services.audit import record as record_audit
from bayline.services.carriers import carrier_outstanding
from bayline.services.clock import utc_now
from bayline.services.payments_receipts import unapplied_receipts
from bayline.services.payments_settle import settle_invoice
from bayline.store import repositories
from bayline.store.db import Database


def draft_invoice(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    period_start: datetime,
    period_end: datetime,
    tax_basis_points: int = 0,
    actor: object,
    moment: datetime | None = None,
) -> Invoice:
    """Build a draft invoice for every visit that departed inside the period."""

    occurred_at = moment or utc_now()
    with database.transaction():
        plan = invoice_planning.plan(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            period_start=period_start,
            period_end=period_end,
            tax_basis_points=tax_basis_points,
        )
        invoice = repositories.invoices.insert(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            number=plan.number,
            period_start=plan.period_start,
            period_end=plan.period_end,
            subtotal_cents=plan.subtotal_cents,
            tax_cents=plan.tax_cents,
            total_cents=plan.total_cents,
            lines=plan.lines,
            moment=occurred_at,
        )
        record_audit(
            database,
            actor=actor,
            action="invoice.draft",
            entity_type="invoice",
            entity_id=invoice.id,
            detail={
                "number": invoice.number,
                "carrier_id": carrier_id,
                "period_start": plan.period_start.isoformat(),
                "period_end": plan.period_end.isoformat(),
                "lines": len(plan.lines),
                "total_cents": plan.total_cents,
            },
            occurred_at=occurred_at,
        )
    return invoice


def issue_invoice(
    database: Database,
    invoice_id: str,
    *,
    term: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Invoice:
    """Issue a draft invoice, setting its due date from the term it is billed on."""

    occurred_at = moment or utc_now()
    days = term_days(term)
    with database.transaction():
        current = repositories.invoices.get(database, invoice_id)
        _hold_against_the_credit_limit(database, current)
        issued = transition(current, "issued", moment=occurred_at, term=days)
        saved = repositories.invoices.save(database, issued, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="invoice.issue",
            entity_type="invoice",
            entity_id=saved.id,
            detail={
                "number": saved.number,
                "due_at": saved.due_at.isoformat() if saved.due_at else None,
                "term_days": days,
            },
            occurred_at=occurred_at,
        )
    return saved


def issue_and_settle(
    database: Database,
    invoice_id: str,
    *,
    term: object = None,
    actor: object,
    moment: datetime | None = None,
) -> tuple[Invoice, list[tuple[str, int]]]:
    """Issue a draft and put the carrier's held money against it.

    A deposit that arrived before the bill existed has nothing to pay until the bill
    is issued, and the moment it is issued is the moment the money can move. The
    allocation itself is `services.payments.settle_invoice`, so the order and the
    ceiling are the ones every other payment uses.
    """

    occurred_at = moment or utc_now()
    invoice = issue_invoice(database, invoice_id, term=term, actor=actor, moment=occurred_at)
    held = [
        receipt
        for receipt, _left in unapplied_receipts(database, carrier_id=invoice.carrier_id)
        if receipt.facility_id == invoice.facility_id
    ]
    if not held:
        # Issuing a bill with no money behind it is the ordinary case, not an error.
        return invoice, []
    applied = settle_invoice(database, invoice.id, actor=actor, moment=occurred_at)
    return repositories.invoices.get(database, invoice.id), applied


def void_preview(database: Database, invoice_id: str) -> VoidPreview:
    """What voiding one invoice would do, without doing it.

    A void detaches every receipt that only named the bill, so the money goes back to
    being held on account; a credit note on the bill goes with it. The operator sees that
    before the money moves, and the blocked flag comes from the same rule the command
    enforces, so a preview cannot promise a void that would then be refused.
    """

    invoice = repositories.invoices.get(database, invoice_id)
    applied = repositories.payments.paid_total_cents(database, invoice_id)
    refunded = repositories.refunds.refunded_total_cents(database, invoice_id)
    notes = repositories.credit_notes.list_for_invoice(database, invoice_id)
    named = repositories.payments.list_naming_invoice(database, invoice_id)
    written_off = repositories.write_offs.written_off_total_cents(database, invoice_id)
    waiting = [
        promise
        for promise in repositories.promises.list_for_invoice(database, invoice_id)
        if promise.state == "open"
    ]
    return VoidPreview(
        number=invoice.number,
        total_cents=invoice.total_cents,
        applied_cents=applied,
        credited_cents=sum(note.amount_cents for note in notes),
        credit_notes=len(notes),
        receipts_to_detach=tuple(receipt.id for receipt in named),
        refunded_cents=refunded,
        written_off_cents=written_off,
        open_promises=len(waiting),
    )


def void_invoice(
    database: Database, invoice_id: str, *, actor: object, moment: datetime | None = None
) -> Invoice:
    """Void an invoice that was raised in error."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.invoices.get(database, invoice_id)
        applied = repositories.payments.paid_total_cents(database, invoice_id)
        refunded = repositories.refunds.refunded_total_cents(database, invoice_id)
        written_off = repositories.write_offs.written_off_total_cents(database, invoice_id)
        waiting = [
            promise
            for promise in repositories.promises.list_for_invoice(database, invoice_id)
            if promise.state == "open"
        ]
        if void_blocked(
            applied_cents=applied,
            refunded_cents=refunded,
            written_off_cents=written_off,
            open_promises=len(waiting),
        ):
            if written_off:
                raise ConflictError(
                    f"invoice {current.number} has {written_off} cents written off; take the "
                    "write-off back before voiding it, or the loss stays on a bill that never "
                    "existed",
                )
            if waiting:
                raise ConflictError(
                    f"invoice {current.number} has {len(waiting)} open promise(s) on it; close "
                    "the promise before voiding the bill",
                )
            if applied:
                raise ConflictError(
                    f"invoice {current.number} carries {applied} cents applied to it; "
                    "money that was spent on a bill cannot be un-spent by a void",
                )
            raise ConflictError(
                f"invoice {current.number} has {refunded} cents refunded against it; "
                "money already sent back cannot be un-spent by a void",
            )
        voided = transition(current, "void", moment=occurred_at)
        saved = repositories.invoices.save(database, voided, moment=occurred_at)
        # A receipt that only named this invoice never paid it: it goes back to being
        # money on account rather than pointing at a bill that no longer exists.
        detached = repositories.payments.detach_from_invoice(database, invoice_id)
        record_audit(
            database,
            actor=actor,
            action="invoice.void",
            entity_type="invoice",
            entity_id=saved.id,
            detail={
                "number": saved.number,
                "previous_status": current.status,
                "receipts_moved_to_account": detached,
            },
            occurred_at=occurred_at,
        )
    return saved


def list_invoices(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    status: str | None = None,
    due_after: datetime | None = None,
    due_before: datetime | None = None,
) -> list[Invoice]:
    """Invoices at a facility, newest period first.

    ``due_after`` and ``due_before`` narrow the list to a window of due dates, which is
    the question a bookkeeper asks before a payment run: which of these bills fall due
    by Friday. Both ends are inclusive, and the boundary rule lives in
    ``domain.invoicing.due_within`` so the list and any report built on it agree.
    """

    invoices = repositories.invoices.list_for_facility(
        database, facility_id, carrier_id=carrier_id, status=status
    )
    if due_after is None and due_before is None:
        return invoices
    return [
        invoice for invoice in invoices if due_within(invoice, after=due_after, before=due_before)
    ]


def mark_invoice_paid(
    database: Database, invoice_id: str, *, actor: object, moment: datetime | None = None
) -> Invoice:
    """Record that the carrier settled an issued invoice."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.invoices.get(database, invoice_id)
        paid = transition(current, "paid", moment=occurred_at)
        saved = repositories.invoices.save(database, paid, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="invoice.pay",
            entity_type="invoice",
            entity_id=saved.id,
            detail={"number": saved.number, "total_cents": saved.total_cents},
            occurred_at=occurred_at,
        )
    return saved


@dataclass(frozen=True, slots=True)
class IssuePreview:
    """What issuing one draft would do, before it is done."""

    number: str
    total_cents: int
    due_at: datetime
    owed_cents: int
    limit_cents: int

    @property
    def over_limit(self) -> bool:
        """Whether the bill would pass what the site agreed to carry for this carrier."""

        return 0 < self.limit_cents < self.owed_cents + self.total_cents


def issue_preview(
    database: Database, invoice_id: str, *, term: object = None, moment: datetime | None = None
) -> IssuePreview:
    """Say what issuing a draft would do, and whether the credit limit would stop it.

    The preview asks the same rule the command enforces, so it cannot promise an issue that
    would then be refused: the due date comes from the same term arithmetic, and the limit is
    the one the carrier carries today.
    """

    occurred_at = moment or utc_now()
    days = term_days(term)
    invoice = repositories.invoices.get(database, invoice_id)
    carrier = repositories.carriers.get(database, invoice.carrier_id)
    return IssuePreview(
        number=invoice.number,
        total_cents=invoice.total_cents,
        due_at=transition(invoice, "issued", moment=occurred_at, term=days).due_at or occurred_at,
        owed_cents=carrier_outstanding(database, carrier.id),
        limit_cents=carrier.credit_limit_cents,
    )


def _hold_against_the_credit_limit(database: Database, invoice: Invoice) -> None:
    """Refuse to issue a bill that would pass what the site agreed to carry.

    The limit is one decision about one account, so the money it is measured against is what
    the carrier owes everywhere. A carrier with no limit set is never held: nothing changes
    for a site that has not made that decision.
    """

    carrier = repositories.carriers.get(database, invoice.carrier_id)
    if carrier.credit_limit_cents <= 0:
        return
    owed = carrier_outstanding(database, carrier.id)
    if not over_the_limit(carrier, outstanding_cents=owed, new_total_cents=invoice.total_cents):
        return
    raise ConflictError(
        f"carrier {carrier.code} owes {owed} cents and its limit is "
        f"{carrier.credit_limit_cents}; issuing {invoice.number} for {invoice.total_cents} "
        "would pass it",
    )
