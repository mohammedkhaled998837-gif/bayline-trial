"""Recording what a carrier promised, and how the promise ended.

The rules live in ``domain.promises``; this module finds the figures they are checked
against, stores the row and writes the decision to the audit trail. A promise moves no
money: the invoice keeps its balance and its status, and the day it was promised for is
kept apart from the day it was given.
"""

from __future__ import annotations

from datetime import date, datetime

from bayline.domain.days import day_of
from bayline.domain.promises import Promise, draft_break, draft_keep, draft_promise
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def promise_invoice(
    database: Database,
    invoice_id: str,
    *,
    amount: object,
    promised_for: date,
    note: object = "",
    actor: object,
    moment: datetime | None = None,
) -> Promise:
    """Record the day a carrier said it would pay an invoice by."""

    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        facility = repositories.facilities.get(database, invoice.facility_id)
        amount_cents, note_text = draft_promise(
            amount=amount,
            promised_for=promised_for,
            note=note,
            invoice=invoice,
            credited_cents=repositories.credit_notes.credited_total_cents(database, invoice_id),
            paid_cents=repositories.payments.paid_total_cents(database, invoice_id),
            refunded_cents=repositories.refunds.refunded_total_cents(database, invoice_id),
            written_off_cents=repositories.write_offs.written_off_total_cents(database, invoice_id),
            today=day_of(occurred_at, facility.timezone),
            open_promises=repositories.promises.list_for_invoice(database, invoice_id),
            open_disputes=sum(
                1
                for dispute in repositories.disputes.list_for_invoice(database, invoice_id)
                if dispute.status == "open"
            ),
        )
        promise = repositories.promises.insert(
            database,
            facility_id=invoice.facility_id,
            invoice_id=invoice.id,
            carrier_id=invoice.carrier_id,
            amount_cents=amount_cents,
            promised_for=promised_for,
            note=note_text,
            moment=occurred_at,
        )
        record_audit(
            database,
            actor=actor,
            action="invoice.promise",
            entity_type="invoice",
            entity_id=invoice.id,
            detail={
                "number": invoice.number,
                "promise": promise.id,
                "amount_cents": amount_cents,
                "promised_for": promised_for.isoformat(),
            },
            occurred_at=occurred_at,
        )
    return promise


def keep_promise(
    database: Database,
    promise_id: str,
    *,
    actor: object,
    moment: datetime | None = None,
) -> Promise:
    """Record that the carrier paid on the day it promised."""

    occurred_at = moment or utc_now()
    with database.transaction():
        promise = repositories.promises.get(database, promise_id)
        draft_keep(promise)
        repositories.promises.mark_kept(database, promise_id, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="invoice.promise_kept",
            entity_type="invoice",
            entity_id=promise.invoice_id,
            detail={"promise": promise.id, "amount_cents": promise.amount_cents},
            occurred_at=occurred_at,
        )
    return repositories.promises.get(database, promise_id)


def break_promise(
    database: Database,
    promise_id: str,
    *,
    reason: object,
    actor: object,
    moment: datetime | None = None,
) -> Promise:
    """Record that the promised day passed without the money, and what happened instead."""

    occurred_at = moment or utc_now()
    with database.transaction():
        promise = repositories.promises.get(database, promise_id)
        reason_text = draft_break(promise, reason=reason)
        repositories.promises.mark_broken(
            database, promise_id, reason=reason_text, moment=occurred_at
        )
        record_audit(
            database,
            actor=actor,
            action="invoice.promise_broken",
            entity_type="invoice",
            entity_id=promise.invoice_id,
            detail={
                "promise": promise.id,
                "amount_cents": promise.amount_cents,
                "reason": reason_text,
            },
            occurred_at=occurred_at,
        )
    return repositories.promises.get(database, promise_id)


def promises_for_invoice(database: Database, invoice_id: str) -> list[Promise]:
    """Every promise on one invoice, oldest first."""

    return repositories.promises.list_for_invoice(database, invoice_id)


def open_promises(database: Database, facility_id: str) -> list[Promise]:
    """The promises at a site that have neither been kept nor broken, soonest first."""

    return [
        promise
        for promise in repositories.promises.list_for_facility(database, facility_id)
        if promise.state == "open"
    ]
