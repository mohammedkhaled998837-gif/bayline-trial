"""SQL for the days carriers said they would pay."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.promises import Promise
from bayline.errors import NotFoundError
from bayline.store.db import Database


def _to_promise(row: sqlite3.Row) -> Promise:
    return Promise(
        id=row["id"],
        facility_id=row["facility_id"],
        invoice_id=row["invoice_id"],
        carrier_id=row["carrier_id"],
        amount_cents=int(row["amount_cents"]),
        promised_for=date.fromisoformat(row["promised_for"]),
        note=row["note"],
        created_at=parse_instant(row["created_at"]),
        kept_at=None if row["kept_at"] is None else parse_instant(row["kept_at"]),
        broken_at=None if row["broken_at"] is None else parse_instant(row["broken_at"]),
        broken_reason=row["broken_reason"],
    )


def insert(
    database: Database,
    *,
    facility_id: str,
    invoice_id: str,
    carrier_id: str,
    amount_cents: int,
    promised_for: date,
    note: str,
    moment: datetime,
) -> Promise:
    """Store one promise and return it with its new identifier."""

    identifier = new_id("prm", moment=moment)
    database.execute(
        "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
        "promised_for, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            facility_id,
            invoice_id,
            carrier_id,
            amount_cents,
            promised_for.isoformat(),
            note,
            format_instant(moment),
        ),
    )
    return Promise(
        id=identifier,
        facility_id=facility_id,
        invoice_id=invoice_id,
        carrier_id=carrier_id,
        amount_cents=amount_cents,
        promised_for=promised_for,
        note=note,
        created_at=moment,
    )


def get(database: Database, promise_id: str) -> Promise:
    """Load one promise, refusing an unknown identifier loudly."""

    row = database.query_one("SELECT * FROM promises WHERE id = ?", (promise_id,))
    if row is None:
        raise NotFoundError(f"promise {promise_id} does not exist")
    return _to_promise(row)


def list_for_invoice(database: Database, invoice_id: str) -> list[Promise]:
    """Every promise on one invoice, oldest first."""

    rows = database.query_all(
        "SELECT * FROM promises WHERE invoice_id = ? ORDER BY promised_for, id",
        (invoice_id,),
    )
    return [_to_promise(row) for row in rows]


def list_for_facility(database: Database, facility_id: str) -> list[Promise]:
    """Every promise at one facility, by the day it was promised for."""

    rows = database.query_all(
        "SELECT * FROM promises WHERE facility_id = ? ORDER BY promised_for, id",
        (facility_id,),
    )
    return [_to_promise(row) for row in rows]


def list_for_carrier(database: Database, carrier_id: str) -> list[Promise]:
    """Every promise one carrier made, by the day it was promised for."""

    rows = database.query_all(
        "SELECT * FROM promises WHERE carrier_id = ? ORDER BY promised_for, id",
        (carrier_id,),
    )
    return [_to_promise(row) for row in rows]


def mark_kept(database: Database, promise_id: str, *, moment: datetime) -> None:
    """Record that the carrier paid on the promise."""

    database.execute(
        "UPDATE promises SET kept_at = ? WHERE id = ?",
        (format_instant(moment), promise_id),
    )


def mark_broken(database: Database, promise_id: str, *, reason: str, moment: datetime) -> None:
    """Record that the day passed without the money."""

    database.execute(
        "UPDATE promises SET broken_at = ?, broken_reason = ? WHERE id = ?",
        (format_instant(moment), reason, promise_id),
    )
