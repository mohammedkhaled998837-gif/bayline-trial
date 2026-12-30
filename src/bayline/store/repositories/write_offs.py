"""SQL for the amounts a site stopped carrying."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.write_offs import WriteOff
from bayline.errors import NotFoundError
from bayline.store.db import Database


def _to_write_off(row: sqlite3.Row) -> WriteOff:
    return WriteOff(
        id=row["id"],
        facility_id=row["facility_id"],
        invoice_id=row["invoice_id"],
        carrier_id=row["carrier_id"],
        amount_cents=int(row["amount_cents"]),
        reason=row["reason"],
        written_at=parse_instant(row["written_at"]),
        created_at=parse_instant(row["created_at"]),
        reversed_at=None if row["reversed_at"] is None else parse_instant(row["reversed_at"]),
    )


def insert(
    database: Database,
    *,
    facility_id: str,
    invoice_id: str,
    carrier_id: str,
    amount_cents: int,
    reason: str,
    written_at: datetime,
    moment: datetime,
) -> WriteOff:
    """Store one write-off and return it with its new identifier."""

    identifier = new_id("wrf", moment=moment)
    database.execute(
        "INSERT INTO write_offs (id, facility_id, invoice_id, carrier_id, amount_cents, reason, "
        "written_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            facility_id,
            invoice_id,
            carrier_id,
            amount_cents,
            reason,
            format_instant(written_at),
            format_instant(moment),
        ),
    )
    return WriteOff(
        id=identifier,
        facility_id=facility_id,
        invoice_id=invoice_id,
        carrier_id=carrier_id,
        amount_cents=amount_cents,
        reason=reason,
        written_at=written_at,
        created_at=moment,
    )


def list_for_invoice(database: Database, invoice_id: str) -> list[WriteOff]:
    """Every write-off against one invoice, oldest first."""

    rows = database.query_all(
        "SELECT * FROM write_offs WHERE invoice_id = ? ORDER BY written_at, id",
        (invoice_id,),
    )
    return [_to_write_off(row) for row in rows]


def list_for_facility(database: Database, facility_id: str) -> list[WriteOff]:
    """Every write-off at one facility, newest first."""

    rows = database.query_all(
        "SELECT * FROM write_offs WHERE facility_id = ? ORDER BY written_at DESC, id DESC",
        (facility_id,),
    )
    return [_to_write_off(row) for row in rows]


def written_off_total_cents(
    database: Database, invoice_id: str, *, until: datetime | None = None
) -> int:
    """How much has been written off one invoice, optionally only by an earlier moment."""

    if until is None:
        row = database.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM write_offs "
            "WHERE invoice_id = ? AND reversed_at IS NULL",
            (invoice_id,),
        )
        return int(row["total"]) if row is not None else 0
    row = database.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM write_offs "
        "WHERE invoice_id = ? AND written_at <= ? AND reversed_at IS NULL",
        (invoice_id, format_instant(until)),
    )
    return int(row["total"]) if row is not None else 0


def get(database: Database, write_off_id: str) -> WriteOff:
    """One write-off by its identifier."""

    row = database.query_one("SELECT * FROM write_offs WHERE id = ?", (write_off_id,))
    if row is None:
        raise NotFoundError(f"no write-off with id {write_off_id}")
    return _to_write_off(row)


def reverse(database: Database, write_off_id: str, *, moment: datetime) -> WriteOff:
    """Mark one write-off as taken back, from ``moment`` on."""

    database.execute(
        "UPDATE write_offs SET reversed_at = ? WHERE id = ?",
        (format_instant(moment), write_off_id),
    )
    return get(database, write_off_id)
