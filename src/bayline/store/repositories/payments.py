"""SQL for payments."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.payments import Payment
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories import payment_allocations


def _to_payment(row: sqlite3.Row) -> Payment:
    return Payment(
        id=row["id"],
        facility_id=row["facility_id"],
        invoice_id=row["invoice_id"],
        carrier_id=row["carrier_id"],
        amount_cents=int(row["amount_cents"]),
        reference=row["reference"],
        received_at=parse_instant(row["received_at"]),
        created_at=parse_instant(row["created_at"]),
    )


def insert(
    database: Database,
    *,
    facility_id: str,
    invoice_id: str | None,
    carrier_id: str,
    amount_cents: int,
    reference: str | None,
    received_at: datetime,
    moment: datetime,
) -> Payment:
    """Store one receipt and return it with its new identifier."""

    identifier = new_id("pay", moment=moment)
    database.execute(
        "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, reference, "
        "received_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            facility_id,
            invoice_id,
            carrier_id,
            amount_cents,
            reference,
            format_instant(received_at),
            format_instant(moment),
        ),
    )
    return Payment(
        id=identifier,
        facility_id=facility_id,
        invoice_id=invoice_id,
        carrier_id=carrier_id,
        amount_cents=amount_cents,
        reference=reference,
        received_at=received_at,
        created_at=moment,
    )


def get(database: Database, payment_id: str) -> Payment:
    """One receipt by its identifier."""

    row = database.query_one("SELECT * FROM payments WHERE id = ?", (payment_id,))
    if row is None:
        raise NotFoundError(f"no receipt with id {payment_id}")
    return _to_payment(row)


def list_for_invoice(database: Database, invoice_id: str) -> list[Payment]:
    """Every receipt applied to one invoice, oldest first.

    The allocation decides this, not the invoice the money was received against: a
    cheque written for one invoice can pay another, and the invoice it paid is the
    one that has to show the money on its page.
    """

    rows = database.query_all(
        "SELECT payments.* FROM payments "
        "JOIN payment_allocations ON payment_allocations.payment_id = payments.id "
        "WHERE payment_allocations.invoice_id = ? "
        "GROUP BY payments.id ORDER BY payments.received_at, payments.id",
        (invoice_id,),
    )
    return [_to_payment(row) for row in rows]


def list_for_facility(database: Database, facility_id: str) -> list[Payment]:
    """Every receipt at one facility, oldest first."""

    rows = database.query_all(
        "SELECT * FROM payments WHERE facility_id = ? ORDER BY received_at, id",
        (facility_id,),
    )
    return [_to_payment(row) for row in rows]


def list_all(database: Database) -> list[Payment]:
    """Every receipt at every facility, oldest first."""

    rows = database.query_all("SELECT * FROM payments ORDER BY received_at, id")
    return [_to_payment(row) for row in rows]


def list_naming_invoice(database: Database, invoice_id: str) -> list[Payment]:
    """Every receipt whose header names one invoice, oldest first.

    This is the set a void moves to money on account, so a preview of a void has to read
    it rather than the allocations: a receipt that arrived for a bill and was never
    applied still names it.
    """

    rows = database.query_all(
        "SELECT * FROM payments WHERE invoice_id = ? ORDER BY received_at, id",
        (invoice_id,),
    )
    return [_to_payment(row) for row in rows]


def detach_from_invoice(database: Database, invoice_id: str) -> int:
    """Move every receipt that names this invoice off it.

    A void takes the bill back; the cheque that arrived for it did not stop existing,
    so the header stops pointing at a bill that is gone and the money is on account.
    Only money applied to the invoice blocks the void, so whatever is left here was
    never charged to it.
    """

    with database.transaction() as connection:
        cursor = connection.execute(
            "UPDATE payments SET invoice_id = NULL WHERE invoice_id = ?",
            (invoice_id,),
        )
        return int(cursor.rowcount)


def received_total_cents(database: Database, invoice_id: str) -> int:
    """Money recorded against one invoice by receipts, applied or not.

    Distinct from ``paid_total_cents``, which counts what allocations charged to
    the invoice. This counts the receipts whose own header names the invoice, so
    a cheque that arrived and has not been spread over anything yet still shows
    up as money sitting against it - which is what a void has to see.
    """

    row = database.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payments WHERE invoice_id = ?",
        (invoice_id,),
    )
    return int(row["total"]) if row is not None else 0


def paid_total_cents(database: Database, invoice_id: str, *, until: datetime | None = None) -> int:
    """How much has already been received against one invoice.

    The money is counted from the allocations rather than from the receipt's own
    invoice: one cheque can settle several invoices, so the allocation is what
    says which invoice was paid and by how much. ``until`` counts only the money
    that had arrived by then.
    """

    return payment_allocations.paid_total_cents(database, invoice_id, until=until)
