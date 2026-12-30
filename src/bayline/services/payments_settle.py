"""Settling: paying invoices out of the money a carrier already has on account.

A settlement is a plan before it is a write: which receipts pay which invoice, oldest
first, and what would move. The preview and the real run read the same plan, so the
figure an operator approves is the figure that lands.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.invoicing import (
    Invoice,
    charged,
)
from bayline.domain.payments import settle_plan
from bayline.errors import ConflictError
from bayline.services.audit import record as record_audit
from bayline.services.billing import outstanding_for, settle_and_record
from bayline.services.clock import utc_now
from bayline.services.payments_receipts import unapplied_receipts
from bayline.store import repositories
from bayline.store.db import Database


def settle_invoice(
    database: Database, invoice_id: str, *, actor: object, moment: datetime | None = None
) -> list[tuple[str, int]]:
    """Pay an invoice from the money its carrier already has on the account.

    The plan comes from ``domain.payments.settle_plan``: oldest receipt first, each
    giving what it holds or what is still owed. An invoice with nothing held against
    it is refused rather than silently left open, because the operator asked for it
    to be settled.
    """

    occurred_at = moment or utc_now()
    with database.transaction():
        invoice = repositories.invoices.get(database, invoice_id)
        if not charged(invoice):
            raise ConflictError(
                f"invoice {invoice.number} is {invoice.status}; "
                f"only an issued invoice can be settled"
            )
        owed = outstanding_for(database, invoice)
        plan = _settle_plan(database, invoice, owed_cents=owed)
        for payment_id, amount_cents in plan:
            repositories.payment_allocations.allocate(
                database,
                payment_id=payment_id,
                invoice_id=invoice.id,
                amount_cents=amount_cents,
                moment=occurred_at,
            )
            record_audit(
                database,
                actor=actor,
                action="payment.settle",
                entity_type="invoice",
                entity_id=invoice.id,
                detail={
                    "number": invoice.number,
                    "receipt": payment_id,
                    "amount_cents": amount_cents,
                },
                occurred_at=occurred_at,
            )
        settle_and_record(
            database,
            invoice,
            actor=actor,
            action="payment.settle",
            detail={"number": invoice.number, "receipts": len(plan), "owed_cents": owed},
            moment=occurred_at,
        )
    return plan


def _settle_plan(database: Database, invoice: Invoice, *, owed_cents: int) -> list[tuple[str, int]]:
    """Which receipts would pay this invoice, and by how much.

    One reader for the command and its preview: the receipts are the ones the carrier holds
    at the invoice's own site, oldest first, and `settle_plan` decides the amounts.
    """

    held = [
        (receipt.id, cents)
        for receipt, cents in unapplied_receipts(database, carrier_id=invoice.carrier_id)
        if receipt.facility_id == invoice.facility_id
    ]
    plan = settle_plan(owed_cents=owed_cents, receipts=held)
    if not plan:
        raise ConflictError(
            f"carrier {invoice.carrier_id} holds no money on account "
            f"to settle {invoice.number} with"
        )
    return plan


def settle_invoice_preview(
    database: Database, invoice_id: str, *, moment: datetime | None = None
) -> list[tuple[str, int]]:
    """What settling one invoice would apply, without writing anything.

    The plan is the one ``settle_invoice`` walks, so the preview cannot promise an
    allocation the command then refuses; an invoice with nothing held behind it raises the
    same refusal, which is the answer the operator needs before they ask for it.
    """

    del moment
    invoice = repositories.invoices.get(database, invoice_id)
    if not charged(invoice):
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; only an issued invoice can be settled"
        )
    return _settle_plan(database, invoice, owed_cents=outstanding_for(database, invoice))


def settle_carrier_preview(
    database: Database, carrier_id: str, *, facility_id: str | None = None
) -> list[tuple[str, list[tuple[str, int]]]]:
    """What a carrier sweep would settle, invoice by invoice, without writing anything.

    Same order, same skip of invoices nobody holds money for, and the same plan per invoice
    as the sweep itself: the preview is the sweep with the writes taken out.
    """

    return [
        (invoice.id, settle_invoice_preview(database, invoice.id))
        for invoice in _open_invoices(database, carrier_id, facility_id=facility_id)
        if unapplied_receipts(database, carrier_id=carrier_id, facility_id=invoice.facility_id)
    ]


def _open_invoices(
    database: Database,
    carrier_id: str,
    *,
    facility_id: str | None = None,
    moment: datetime | None = None,
) -> list[Invoice]:
    """A carrier's open invoices, oldest first, at one site or across all of them."""

    facilities = (
        [repositories.facilities.get(database, facility_id)]
        if facility_id is not None
        else repositories.facilities.list_all(database)
    )
    order = moment or utc_now()
    return sorted(
        (
            invoice
            for facility in facilities
            for invoice in repositories.invoices.list_for_facility(
                database, facility.id, carrier_id=carrier_id
            )
            if charged(invoice)
        ),
        key=lambda invoice: (invoice.issued_at or order, invoice.number),
    )


def settle_carrier(
    database: Database,
    carrier_id: str,
    *,
    facility_id: str | None = None,
    actor: object,
    moment: datetime | None = None,
) -> list[tuple[str, list[tuple[str, int]]]]:
    """Settle a carrier's open invoices, oldest first, from the money it holds.

    The month-end sweep a bookkeeper does by hand: the holding pays the oldest invoice
    first and goes as far as it goes, so the last invoice it reaches may take a part
    payment. Nothing is invented when the money runs out, and an invoice with no
    holding behind it is left alone.
    """

    occurred_at = moment or utc_now()
    invoices = _open_invoices(database, carrier_id, facility_id=facility_id, moment=occurred_at)
    settled: list[tuple[str, list[tuple[str, int]]]] = []
    for invoice in invoices:
        if not unapplied_receipts(database, carrier_id=carrier_id, facility_id=invoice.facility_id):
            continue
        try:
            plan = settle_invoice(database, invoice.id, actor=actor, moment=occurred_at)
        except ConflictError:
            continue
        settled.append((invoice.id, plan))
    return settled
