"""SQL for credit notes."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.credits import CreditNote
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database


def _to_credit(row: sqlite3.Row) -> CreditNote:
    return CreditNote(
        id=row["id"],
        facility_id=row["facility_id"],
        invoice_id=row["invoice_id"],
        carrier_id=row["carrier_id"],
        number=row["number"],
        amount_cents=int(row["amount_cents"]),
        reason=row["reason"],
        created_at=parse_instant(row["created_at"]),
        tax_cents=int(row["tax_cents"]),
        reversed_at=None if row["reversed_at"] is None else parse_instant(row["reversed_at"]),
    )


def insert(
    database: Database,
    *,
    facility_id: str,
    invoice_id: str,
    carrier_id: str,
    number: str,
    amount_cents: int,
    tax_cents: int,
    reason: str,
    moment: datetime,
) -> CreditNote:
    """Store one credit note and return it with its new identifier."""

    identifier = new_id("crd", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO credit_notes (id, facility_id, invoice_id, carrier_id, number, amount_cents, "
        "tax_cents, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            facility_id,
            invoice_id,
            carrier_id,
            number,
            amount_cents,
            tax_cents,
            reason,
            stamp,
        ),
    )
    return CreditNote(
        id=identifier,
        facility_id=facility_id,
        invoice_id=invoice_id,
        carrier_id=carrier_id,
        number=number,
        amount_cents=amount_cents,
        reason=reason,
        created_at=moment,
        tax_cents=tax_cents,
    )


def get(database: Database, note_id: str) -> CreditNote:
    """One credit note by its identifier."""

    row = database.query_one("SELECT * FROM credit_notes WHERE id = ?", (note_id,))
    if row is None:
        raise NotFoundError(f"no credit note with id {note_id}")
    return _to_credit(row)


def list_for_invoice(database: Database, invoice_id: str) -> list[CreditNote]:
    """Every credit note raised against one invoice, oldest first."""

    rows = database.query_all(
        "SELECT * FROM credit_notes WHERE invoice_id = ? ORDER BY created_at, number",
        (invoice_id,),
    )
    return [_to_credit(row) for row in rows]


def list_for_facility(database: Database, facility_id: str) -> list[CreditNote]:
    """Every credit note raised at one facility, newest first."""

    rows = database.query_all(
        "SELECT * FROM credit_notes WHERE facility_id = ? ORDER BY created_at DESC, number DESC",
        (facility_id,),
    )
    return [_to_credit(row) for row in rows]


def credited_total_cents(
    database: Database, invoice_id: str, *, until: datetime | None = None
) -> int:
    """How much has already been credited against one invoice.

    ``until`` answers the same question as of an earlier moment, which is what a
    report written about a past month needs: a credit raised afterwards was not
    part of that month's books. A credit note that was reversed stops counting
    from the moment it was reversed, so the two questions stay separable.
    """

    if until is None:
        row = database.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM credit_notes "
            "WHERE invoice_id = ? AND reversed_at IS NULL",
            (invoice_id,),
        )
        return int(row["total"]) if row is not None else 0
    row = database.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM credit_notes "
        "WHERE invoice_id = ? AND created_at <= ? AND (reversed_at IS NULL OR reversed_at > ?)",
        (invoice_id, format_instant(until), format_instant(until)),
    )
    return 0 if row is None else int(row["total"])


def reverse(database: Database, note_id: str, *, moment: datetime) -> None:
    """Mark one credit note as taken back, keeping the row and its number."""

    database.execute(
        "UPDATE credit_notes SET reversed_at = ? WHERE id = ?",
        (format_instant(moment), note_id),
    )


def next_sequence(database: Database, facility_id: str, year: int) -> int:
    """The next credit note number for a facility in one calendar year."""

    row = database.query_one(
        "SELECT COUNT(*) AS used FROM credit_notes WHERE facility_id = ? AND number LIKE ?",
        (facility_id, f"CN-%-{year}-%"),
    )
    return int(row["used"]) + 1 if row is not None else 1
