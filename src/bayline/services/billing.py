"""The one place that answers "what is still owed on this invoice?".

Credit notes and receipts both reduce an invoice, and every surface that shows
money — the statement, the aging report, the `invoice pay` default — has to
count them the same way or two screens will disagree. This is that sum.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.invoicing import Invoice, transition
from bayline.domain.invoicing import outstanding_cents as invoice_outstanding_cents
from bayline.services.audit import record as record_audit
from bayline.store import repositories
from bayline.store.db import Database


def outstanding_cents(database: Database, invoice_id: str, *, as_of: datetime | None = None) -> int:
    """What is left to pay once credit notes and receipts are counted."""

    return outstanding_for(database, repositories.invoices.get(database, invoice_id), as_of=as_of)


def outstanding_for(database: Database, invoice: Invoice, *, as_of: datetime | None = None) -> int:
    """What one already-loaded invoice still owes.

    The counters a dashboard exports and the money screens both come through
    here, so the site total and the invoice page cannot disagree. ``as_of`` answers
    the same question about an earlier moment: only the credits raised and the
    money that arrived by then are counted, which is what a report about a past
    month is asking.
    """

    refunded = repositories.refunds.refunded_total_cents(database, invoice.id, until=as_of)
    received = repositories.payments.paid_total_cents(database, invoice.id, until=as_of)
    written_off = repositories.write_offs.written_off_total_cents(database, invoice.id, until=as_of)
    return invoice_outstanding_cents(
        invoice,
        credited_cents=repositories.credit_notes.credited_total_cents(
            database, invoice.id, until=as_of
        ),
        # Money sent back is money that did not stay, so the invoice owes it again.
        paid_cents=received - refunded,
        written_off_cents=written_off,
    )


def owed_before_write_offs(
    database: Database, invoice: Invoice, *, as_of: datetime | None = None
) -> int:
    """What the invoice owed before the site stopped carrying any of it.

    The money check asks this question twice - was a write-off more than the debt, and do
    open promises ask for more than the debt - and both have to read the same arithmetic the
    balance itself uses, or the check would name rows the product is happy with. Only the
    write-offs are left out; credits, receipts and refunds count exactly as they do in
    ``outstanding_for``.
    """

    refunded = repositories.refunds.refunded_total_cents(database, invoice.id, until=as_of)
    received = repositories.payments.paid_total_cents(database, invoice.id, until=as_of)
    return invoice_outstanding_cents(
        invoice,
        credited_cents=repositories.credit_notes.credited_total_cents(
            database, invoice.id, until=as_of
        ),
        paid_cents=received - refunded,
    )


def settle_if_covered(database: Database, invoice: Invoice, *, moment: datetime) -> Invoice:
    """Close an issued invoice once nothing is owed on it any more.

    A receipt empties an invoice through its allocation and a credit note can
    empty one on its own, so both callers come through here rather than each
    deciding for itself when an invoice is finished. An invoice that is already
    paid, still owed on, or void is returned untouched.
    """

    if invoice.status != "issued" or outstanding_for(database, invoice) > 0:
        return invoice
    closed = transition(invoice, "paid", moment=moment)
    repositories.invoices.save(database, closed, moment=moment)
    return closed


def reopen_if_owing(database: Database, invoice: Invoice, *, moment: datetime) -> Invoice:
    """Move a paid invoice back to issued when the money no longer covers it.

    A refund, a credit reversal and a take-back of applied money all leave an
    invoice owing something it had been closed against. The aging report, the
    portfolio and the reminder letter all count issued invoices, so an invoice
    left at paid is money owed that no report can see. Written once, because the
    three callers were each deciding it for themselves.
    """

    if invoice.status != "paid":
        return invoice
    credited = repositories.credit_notes.credited_total_cents(database, invoice.id)
    received = repositories.payments.paid_total_cents(database, invoice.id)
    refunded = repositories.refunds.refunded_total_cents(database, invoice.id)
    owed = invoice_outstanding_cents(
        invoice, credited_cents=credited, paid_cents=received - refunded
    )
    if owed <= 0:
        return invoice
    return repositories.invoices.save(
        database, transition(invoice, "issued", moment=moment), moment=moment
    )


def settle_and_record(
    database: Database,
    invoice: Invoice,
    *,
    actor: object,
    action: str,
    detail: dict[str, object],
    moment: datetime,
) -> Invoice:
    """Close an invoice if the money covers it, then record what did it.

    A receipt, an allocation and a credit note all end the same way: the invoice
    is asked whether it is covered, and the audit line says whether it closed.
    That pair is written once here so the three callers cannot answer "did this
    close the invoice" differently.
    """

    closed = settle_if_covered(database, invoice, moment=moment)
    record_audit(
        database,
        actor=actor,
        action=action,
        entity_type="invoice",
        entity_id=invoice.id,
        detail={**detail, "settled": closed.status == "paid"},
        occurred_at=moment,
    )
    return closed
