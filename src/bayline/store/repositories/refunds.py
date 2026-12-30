"""SQL for refunds: money sent back to a carrier."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.refunds import Refund
from bayline.errors import NotFoundError
from bayline.store.db import Database


def _to_refund(row: sqlite3.Row) -> Refund:
    return Refund(
        id=row["id"],
        facility_id=row["facility_id"],
        invoice_id=row["invoice_id"],
        carrier_id=row["carrier_id"],
        amount_cents=int(row["amount_cents"]),
        reason=row["reason"],
        refunded_at=parse_instant(row["refunded_at"]),
        created_at=parse_instant(row["created_at"]),
        payment_id=row["payment_id"],
    )


def insert(
    database: Database,
    *,
    facility_id: str,
    invoice_id: str | None,
    carrier_id: str,
    amount_cents: int,
    reason: str,
    refunded_at: datetime,
    moment: datetime,
    payment_id: str | None = None,
) -> Refund:
    """Store one refund and return it with its new identifier.

    ``payment_id`` is set when the money being sent back never reached an
    invoice: it came in on a receipt and sat on account.
    """

    identifier = new_id("ref", moment=moment)
    database.execute(
        "INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, reason, "
        "refunded_at, created_at, payment_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            facility_id,
            invoice_id,
            carrier_id,
            amount_cents,
            reason,
            format_instant(refunded_at),
            format_instant(moment),
            payment_id,
        ),
    )
    return Refund(
        id=identifier,
        facility_id=facility_id,
        invoice_id=invoice_id,
        carrier_id=carrier_id,
        amount_cents=amount_cents,
        reason=reason,
        refunded_at=refunded_at,
        created_at=moment,
        payment_id=payment_id,
    )


def get(database: Database, refund_id: str) -> Refund:
    """One refund by its identifier."""

    row = database.query_one("SELECT * FROM refunds WHERE id = ?", (refund_id,))
    if row is None:
        raise NotFoundError(f"no refund with id {refund_id}")
    return _to_refund(row)


def list_for_invoice(database: Database, invoice_id: str) -> list[Refund]:
    """Every refund of this invoice's own money, oldest first.

    A refund of money that sat on a receipt names the invoice the receipt arrived
    against, but it is the receipt's story: it goes back to the carrier while this
    bill stayed paid. It is listed by ``list_for_payment`` instead.
    """

    rows = database.query_all(
        "SELECT * FROM refunds WHERE invoice_id = ? AND payment_id IS NULL "
        "ORDER BY refunded_at, id",
        (invoice_id,),
    )
    return [_to_refund(row) for row in rows]


def list_for_payment(database: Database, payment_id: str) -> list[Refund]:
    """Every refund of money that came in on one receipt and reached no invoice."""

    rows = database.query_all(
        "SELECT * FROM refunds WHERE payment_id = ? ORDER BY refunded_at, id", (payment_id,)
    )
    return [_to_refund(row) for row in rows]


def list_for_facility(database: Database, facility_id: str) -> list[Refund]:
    """Every refund at one facility, oldest first."""

    rows = database.query_all(
        "SELECT * FROM refunds WHERE facility_id = ? ORDER BY refunded_at, id", (facility_id,)
    )
    return [_to_refund(row) for row in rows]


def refunded_total_cents(
    database: Database, invoice_id: str, *, until: datetime | None = None
) -> int:
    """How much of an invoice's own money has been sent back, or by a moment.

    Only refunds of money that reached the invoice count here: a refund of money
    that came in and sat on a receipt never reduced what the invoice owes, so it
    cannot raise it again. ``payment_id IS NULL`` is that distinction.
    """

    if until is None:
        row = database.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM refunds "
            "WHERE invoice_id = ? AND payment_id IS NULL",
            (invoice_id,),
        )
    else:
        row = database.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM refunds "
            "WHERE invoice_id = ? AND payment_id IS NULL AND refunded_at <= ?",
            (invoice_id, format_instant(until)),
        )
    return int(row["total"]) if row is not None else 0


def refunded_from_receipt_cents(database: Database, payment_id: str) -> int:
    """How much of one receipt's money on account has already gone back."""

    row = database.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM refunds WHERE payment_id = ?",
        (payment_id,),
    )
    return 0 if row is None else int(row["total"])
