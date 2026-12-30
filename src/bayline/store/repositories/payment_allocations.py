"""SQL for payment allocations: which invoice a receipt paid, and how much of it."""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.store.db import Database


def allocate(
    database: Database,
    *,
    payment_id: str,
    invoice_id: str,
    amount_cents: int,
    moment: datetime,
) -> None:
    """Record that part of one receipt paid part of one invoice.

    One receipt and one invoice share a single row, so applying more of the same
    cheque to the same invoice adds to what is already recorded there rather than
    writing a second row for the same pair. Both ceilings were checked against the
    receipt and the invoice before this runs, so the sum cannot overshoot either.
    """

    database.execute(
        "INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (payment_id, invoice_id) DO UPDATE SET "
        "amount_cents = payment_allocations.amount_cents + excluded.amount_cents",
        (
            new_id("pal", moment=moment),
            payment_id,
            invoice_id,
            amount_cents,
            format_instant(moment),
        ),
    )


def allocated_between_cents(database: Database, payment_id: str, invoice_id: str) -> int:
    """How much of one receipt is applied to one invoice."""

    row = database.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payment_allocations "
        "WHERE payment_id = ? AND invoice_id = ?",
        (payment_id, invoice_id),
    )
    return 0 if row is None else int(row["total"])


def unapply(
    database: Database,
    *,
    payment_id: str,
    invoice_id: str,
    amount_cents: int,
) -> None:
    """Take part of one receipt back off one invoice.

    The pair shares one row, so taking money off is a subtraction on that row and
    a delete when nothing is left: an allocation of zero is not a fact anybody
    wants to read back.
    """

    remaining = allocated_between_cents(database, payment_id, invoice_id) - amount_cents
    if remaining > 0:
        database.execute(
            "UPDATE payment_allocations SET amount_cents = ? "
            "WHERE payment_id = ? AND invoice_id = ?",
            (remaining, payment_id, invoice_id),
        )
        return
    database.execute(
        "DELETE FROM payment_allocations WHERE payment_id = ? AND invoice_id = ?",
        (payment_id, invoice_id),
    )


def _total(database: Database, column: str, value: str) -> int:
    row = database.query_one(
        # Only a column name from this module's own two callers is assembled here.
        f"SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payment_allocations "
        f"WHERE {column} = ?",
        (value,),
    )
    return 0 if row is None else int(row["total"])


def allocated_total_cents(database: Database, payment_id: str) -> int:
    """How much of one receipt has been applied to invoices."""

    return _total(database, "payment_id", payment_id)


def paid_total_cents(database: Database, invoice_id: str, *, until: datetime | None = None) -> int:
    """How much of an invoice has been paid, across every receipt that touched it.

    ``until`` counts only the money that had arrived by then, so a report about a
    past month does not read a cheque banked later as already paid.
    """

    if until is not None:
        row = database.query_one(
            "SELECT COALESCE(SUM(payment_allocations.amount_cents), 0) AS total "
            "FROM payment_allocations JOIN payments "
            "ON payments.id = payment_allocations.payment_id "
            "WHERE payment_allocations.invoice_id = ? AND payments.received_at <= ?",
            (invoice_id, format_instant(until)),
        )
        return 0 if row is None else int(row["total"])

    return _total(database, "invoice_id", invoice_id)


def for_invoice(database: Database, invoice_id: str) -> list[tuple[str, int]]:
    """Every allocation against one invoice, as ``(payment_id, amount_cents)``."""

    rows = database.query_all(
        "SELECT payment_id, amount_cents FROM payment_allocations WHERE invoice_id = ? "
        "ORDER BY rowid",
        (invoice_id,),
    )
    return [(row["payment_id"], int(row["amount_cents"])) for row in rows]


def dated_for_payment(database: Database, payment_id: str) -> list[tuple[datetime, str, int]]:
    """Every allocation of one receipt with the day it was made, oldest first."""

    rows = database.query_all(
        "SELECT created_at, invoice_id, amount_cents FROM payment_allocations "
        "WHERE payment_id = ? ORDER BY created_at, rowid",
        (payment_id,),
    )
    return [
        (parse_instant(row["created_at"]), row["invoice_id"], int(row["amount_cents"]))
        for row in rows
    ]


def for_payment(database: Database, payment_id: str) -> list[tuple[str, int]]:
    """Every allocation of one receipt, as ``(invoice_id, amount_cents)``."""

    rows = database.query_all(
        "SELECT invoice_id, amount_cents FROM payment_allocations WHERE payment_id = ? "
        "ORDER BY rowid",
        (payment_id,),
    )
    return [(row["invoice_id"], int(row["amount_cents"])) for row in rows]


def count_for_invoice(database: Database, invoice_id: str) -> int:
    """How many allocations an invoice carries, used to refuse voiding it."""

    row = database.query_one(
        "SELECT COUNT(*) AS used FROM payment_allocations WHERE invoice_id = ?",
        (invoice_id,),
    )
    return 0 if row is None else int(row["used"])
