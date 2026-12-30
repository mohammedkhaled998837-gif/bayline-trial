"""SQL for the facility registry."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.facilities import Facility, FacilityDraft
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row


def _to_facility(row: sqlite3.Row) -> Facility:
    return Facility(
        id=row["id"],
        code=row["code"],
        name=row["name"],
        timezone=row["timezone"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
    )


def insert(database: Database, draft: FacilityDraft, *, moment: datetime) -> Facility:
    """Store a validated facility and return it with its new identifier."""

    identifier = new_id("fac", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO facilities (id, code, name, timezone, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (identifier, draft.code, draft.name, draft.timezone, stamp, stamp),
    )
    return Facility(
        id=identifier,
        code=draft.code,
        name=draft.name,
        timezone=draft.timezone,
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, facility_id: str) -> Facility:
    """Load one facility, refusing an unknown identifier loudly."""

    row = database.query_one("SELECT * FROM facilities WHERE id = ?", (facility_id,))
    if row is None:
        raise NotFoundError(f"facility {facility_id} does not exist")
    return _to_facility(row)


def find_by_code(database: Database, code: str) -> Facility | None:
    """Look a facility up by its operator-facing code."""

    row = database.query_one("SELECT * FROM facilities WHERE code = ?", (code,))
    return None if row is None else _to_facility(row)


def list_all(database: Database) -> list[Facility]:
    """Every facility, ordered by code so reports are stable."""

    rows = database.query_all("SELECT * FROM facilities ORDER BY code")
    return [_to_facility(row) for row in rows]


def save(database: Database, facility: Facility, *, moment: datetime) -> Facility:
    """Persist a changed facility and return it stamped with the update instant."""

    updated = Facility(
        id=facility.id,
        code=facility.code,
        name=facility.name,
        timezone=facility.timezone,
        created_at=facility.created_at,
        updated_at=moment,
    )
    cursor = database.execute(
        "UPDATE facilities SET name = ?, timezone = ?, updated_at = ? WHERE id = ?",
        (updated.name, updated.timezone, format_instant(moment), updated.id),
    )
    require_row(cursor, entity="facility", identifier=updated.id)
    return updated
