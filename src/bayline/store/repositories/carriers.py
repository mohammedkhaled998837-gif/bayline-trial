"""SQL for the carrier registry."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.carriers import Carrier, CarrierDraft
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row


def _to_carrier(row: sqlite3.Row) -> Carrier:
    return Carrier(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        scac=row["scac"],
        contact_email=row["contact_email"],
        status=row["status"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
        credit_limit_cents=int(row["credit_limit_cents"]),
    )


def insert(database: Database, draft: CarrierDraft, *, moment: datetime) -> Carrier:
    """Store a validated carrier and return it with its new identifier."""

    identifier = new_id("car", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO carriers (id, code, name, scac, contact_email, status, created_at, "
        "updated_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
        (identifier, draft.code, draft.name, draft.scac, draft.contact_email, stamp, stamp),
    )
    return Carrier(
        id=identifier,
        code=draft.code,
        name=draft.name,
        scac=draft.scac,
        contact_email=draft.contact_email,
        status="active",
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, carrier_id: str) -> Carrier:
    """Load one carrier by identifier."""

    row = database.query_one("SELECT * FROM carriers WHERE id = ?", (carrier_id,))
    if row is None:
        raise NotFoundError(f"carrier {carrier_id} does not exist")
    return _to_carrier(row)


def find_by_code(database: Database, code: str) -> Carrier | None:
    """Look a carrier up by its operator-facing code."""

    row = database.query_one("SELECT * FROM carriers WHERE code = ?", (code,))
    return None if row is None else _to_carrier(row)


def list_all(database: Database) -> list[Carrier]:
    """Every carrier, ordered by code."""

    rows = database.query_all("SELECT * FROM carriers ORDER BY code")
    return [_to_carrier(row) for row in rows]


def save(database: Database, carrier: Carrier, *, moment: datetime) -> Carrier:
    """Persist a changed carrier."""

    updated = Carrier(
        id=carrier.id,
        code=carrier.code,
        name=carrier.name,
        scac=carrier.scac,
        contact_email=carrier.contact_email,
        status=carrier.status,
        created_at=carrier.created_at,
        updated_at=moment,
        credit_limit_cents=carrier.credit_limit_cents,
    )
    cursor = database.execute(
        "UPDATE carriers SET name = ?, contact_email = ?, status = ?, credit_limit_cents = ?, "
        "updated_at = ? WHERE id = ?",
        (
            updated.name,
            updated.contact_email,
            updated.status,
            updated.credit_limit_cents,
            format_instant(moment),
            updated.id,
        ),
    )
    require_row(cursor, entity="carrier", identifier=updated.id)
    return updated
