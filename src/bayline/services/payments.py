"""Payment use cases: receive money, and close the invoice when it is covered."""

from __future__ import annotations

from datetime import datetime

from bayline.domain.invoicing import (
    Invoice,
    charged,
)
from bayline.domain.payments import (
    Payment,
    arrival,
    draft_allocation,
    draft_payment,
    draft_unallocation,
    positive_cents,
    spread_plan,
    unallocated_cents,
)
from bayline.domain.validation import optional_text, require_text
from bayline.errors import ConflictError
from bayline.services.audit import record as record_audit
from bayline.services.billing import outstanding_for, reopen_if_owing, settle_and_record
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def record_payment(
    database: Database,
    invoice_id: str,
    *,
    amount: object,
    reference: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Payment:
    """Receive money against an invoice, closing it when nothing is left.

    The receipt and the status change share one transaction: a carrier is never
    shown an invoice that is still open after the money that closes it landed.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        credited = repositories.credit_notes.credited_total_cents(database, invoice_id)
        already = repositories.payments.paid_total_cents(database, invoice_id)
        amount_cents, note_reference = draft_payment(
            amount=amount,
            reference=reference,
            invoice=invoice,
            credited_cents=credited,
            paid_cents=already,
            written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice_id),
        )
        receipt = _store_receipt(
            database,
            invoice,
            amount_cents=amount_cents,
            reference=note_reference,
            moment=occurred_at,
            received_at=occurred_at,
        )
        repositories.payment_allocations.allocate(
            database,
            payment_id=receipt.id,
            invoice_id=invoice.id,
            amount_cents=amount_cents,
            moment=occurred_at,
        )
        settle_and_record(
            database,
            invoice,
            actor=actor,
            action="invoice.payment",
            detail={
                "number": invoice.number,
                "amount_cents": amount_cents,
                "reference": note_reference,
            },
            moment=occurred_at,
        )
    return receipt


def receive_on_account(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    amount: object,
    reference: object = None,
    received_at: datetime | None = None,
    actor: object,
    moment: datetime | None = None,
) -> Payment:
    """Record money that arrived with no invoice to sit against.

    A carrier paying a deposit, or paying before the month is billed, has given the
    site money it has not charged for. The receipt names the site and the carrier
    and no invoice, and `payment settle`, `payment spread` and `payment unapplied`
    pick it up from there like any other holding.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        facility = repositories.facilities.get(database, facility_id)
        carrier = repositories.carriers.get(database, carrier_id)
        amount_cents = positive_cents(amount)
        receipt = repositories.payments.insert(
            database,
            facility_id=facility.id,
            invoice_id=None,
            carrier_id=carrier.id,
            amount_cents=amount_cents,
            reference=optional_text(reference, "reference", max_length=120),
            received_at=arrival(occurred_at, received_at),
            moment=occurred_at,
        )
        record_audit(
            database,
            actor=actor,
            action="payment.receive_on_account",
            entity_type="facility",
            entity_id=facility.id,
            detail={
                "receipt": receipt.id,
                "carrier": carrier.id,
                "amount_cents": amount_cents,
            },
            occurred_at=occurred_at,
        )
    return receipt


def payments_for_invoice(database: Database, invoice_id: str) -> list[Payment]:
    """Every receipt against one invoice."""

    repositories.invoices.get(database, invoice_id)
    return repositories.payments.list_for_invoice(database, invoice_id)


def receive_payment(
    database: Database,
    invoice_id: str,
    *,
    amount: object,
    reference: object = None,
    received_at: datetime | None = None,
    actor: object,
    moment: datetime | None = None,
) -> Payment:
    """Record money that arrived against a carrier, before saying which invoices it pays.

    A cheque is often written for more than one invoice, so the receipt is stored
    on the invoice it arrived against and left unallocated: `payment allocate`
    then spreads it over the invoices it actually settles.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        header = repositories.invoices.get(database, invoice_id)
        if not charged(header):
            raise ConflictError(
                f"invoice {header.number} is {header.status}; money cannot be received against it",
            )
        amount_cents = positive_cents(amount)
        receipt = _store_receipt(
            database,
            header,
            amount_cents=amount_cents,
            reference=optional_text(reference, "reference", max_length=120),
            moment=occurred_at,
            received_at=arrival(occurred_at, received_at),
        )
        record_audit(
            database,
            actor=actor,
            action="payment.receive",
            entity_type="invoice",
            entity_id=header.id,
            detail={"number": header.number, "receipt": receipt.id, "amount_cents": amount_cents},
            occurred_at=occurred_at,
        )
    return receipt


def allocate_payment(
    database: Database,
    payment_id: str,
    invoice_id: str,
    *,
    amount: object,
    actor: object,
    moment: datetime | None = None,
) -> Payment:
    """Apply part of a receipt to one invoice, closing the invoice when it is covered."""

    occurred_at = moment or utc_now()
    with database.transaction():
        receipt = repositories.payments.get(database, payment_id)
        invoice = repositories.invoices.get(database, invoice_id)
        credited = repositories.credit_notes.credited_total_cents(database, invoice_id)
        paid = repositories.payments.paid_total_cents(database, invoice_id)
        allocated = repositories.payment_allocations.allocated_total_cents(database, payment_id)
        refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
        amount_cents = draft_allocation(
            amount=amount,
            invoice=invoice,
            payment=receipt,
            credited_cents=credited,
            paid_cents=paid,
            allocated_cents=allocated,
            refunded_cents=refunded,
            written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice_id),
        )
        repositories.payment_allocations.allocate(
            database,
            payment_id=payment_id,
            invoice_id=invoice_id,
            amount_cents=amount_cents,
            moment=occurred_at,
        )
        settle_and_record(
            database,
            invoice,
            actor=actor,
            action="payment.allocate",
            detail={
                "number": invoice.number,
                "receipt": payment_id,
                "amount_cents": amount_cents,
            },
            moment=occurred_at,
        )
    return receipt


def unapply_payment(
    database: Database,
    payment_id: str,
    invoice_id: str,
    *,
    amount: object,
    reason: object,
    actor: object,
    moment: datetime | None = None,
) -> Payment:
    """Take part of a receipt back off an invoice it was applied to by mistake.

    The invoice owes the money again, and one it had been closed by goes back to
    issued, the same way a refund reopens one. The receipt keeps the money: it is
    still in the bank, it is just no longer charged to that invoice.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        receipt = repositories.payments.get(database, payment_id)
        invoice = repositories.invoices.get(database, invoice_id)
        allocated = repositories.payment_allocations.allocated_between_cents(
            database, payment_id, invoice_id
        )
        amount_cents = draft_unallocation(
            amount=amount, invoice=invoice, payment=receipt, allocated_cents=allocated
        )
        note_reason = require_text(reason, "reason", max_length=200)
        repositories.payment_allocations.unapply(
            database, payment_id=payment_id, invoice_id=invoice_id, amount_cents=amount_cents
        )
        reopened = invoice.status == "paid"
        invoice = reopen_if_owing(database, invoice, moment=occurred_at)
        reopened = reopened and invoice.status == "issued"
        record_audit(
            database,
            actor=actor,
            action="payment.unapply",
            entity_type="invoice",
            entity_id=invoice.id,
            detail={
                "number": invoice.number,
                "receipt": payment_id,
                "amount_cents": amount_cents,
                "reason": note_reason,
                "reopened": reopened,
            },
            occurred_at=occurred_at,
        )
    return receipt


def spread_payment(
    database: Database, payment_id: str, *, actor: object, moment: datetime | None = None
) -> list[tuple[str, int]]:
    """Apply a receipt's remainder to the carrier's oldest open invoices.

    The plan comes from ``domain.payments.spread_plan`` so the order and the ceiling
    are one rule; this walks it, allocating and closing each invoice the way a single
    allocation does, and answers what went where.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        receipt, available, owed = _spread_inputs(database, payment_id, moment=occurred_at)
        plan = spread_plan(available_cents=available, owed=owed)
        if not plan:
            raise ConflictError(
                f"carrier {receipt.carrier_id} has no open invoice to apply money to"
            )
        applied: list[tuple[str, int]] = []
        for invoice_id, amount_cents in plan:
            invoice = repositories.invoices.get(database, invoice_id)
            repositories.payment_allocations.allocate(
                database,
                payment_id=payment_id,
                invoice_id=invoice_id,
                amount_cents=amount_cents,
                moment=occurred_at,
            )
            settle_and_record(
                database,
                invoice,
                actor=actor,
                action="payment.spread",
                detail={
                    "number": invoice.number,
                    "receipt": payment_id,
                    "amount_cents": amount_cents,
                },
                moment=occurred_at,
            )
            applied.append((invoice_id, amount_cents))
    return applied


def spread_preview(
    database: Database, payment_id: str, *, moment: datetime | None = None
) -> list[tuple[str, int]]:
    """What a spread would apply, without writing anything.

    The preview reads the receipt and the open invoices through the same
    ``_spread_inputs`` the real spread uses and walks the same ``spread_plan``, so it
    cannot promise an allocation the command then refuses. It is the check an operator
    wants before a round cheque is spread over five bills.
    """

    _receipt, available, owed = _spread_inputs(database, payment_id, moment=moment or utc_now())
    return spread_plan(available_cents=available, owed=owed)


def _spread_inputs(
    database: Database, payment_id: str, *, moment: datetime
) -> tuple[Payment, int, list[tuple[str, int]]]:
    """The receipt, what it still holds, and what each open invoice of that carrier owes.

    One reader for both the preview and the write, so the two cannot disagree about
    which invoices are open or what order the carrier's money walks them in.
    """

    receipt = repositories.payments.get(database, payment_id)
    allocated = repositories.payment_allocations.allocated_total_cents(database, payment_id)
    refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
    available = unallocated_cents(receipt, allocated_cents=allocated, refunded_cents=refunded)
    if available <= 0:
        raise ConflictError(f"receipt {payment_id} holds no money left to apply")
    open_invoices = [
        invoice
        for invoice in repositories.invoices.list_for_facility(
            database, receipt.facility_id, carrier_id=receipt.carrier_id
        )
        if charged(invoice)
    ]
    open_invoices.sort(key=lambda invoice: (invoice.issued_at or moment, invoice.number))
    owed = [(invoice.id, outstanding_for(database, invoice)) for invoice in open_invoices]
    if not owed:
        raise ConflictError(f"carrier {receipt.carrier_id} has no open invoice to apply money to")
    return receipt, available, owed


def allocations_for_payment(database: Database, payment_id: str) -> list[tuple[str, int]]:
    """Which invoices one receipt has been applied to, and by how much."""

    repositories.payments.get(database, payment_id)
    return repositories.payment_allocations.for_payment(database, payment_id)


def _store_receipt(
    database: Database,
    invoice: Invoice,
    *,
    amount_cents: int,
    reference: str | None,
    moment: datetime,
    received_at: datetime,
) -> Payment:
    """Store one receipt against the invoice it arrived with."""

    return repositories.payments.insert(
        database,
        facility_id=invoice.facility_id,
        invoice_id=invoice.id,
        carrier_id=invoice.carrier_id,
        amount_cents=amount_cents,
        reference=reference,
        received_at=received_at,
        moment=moment,
    )
