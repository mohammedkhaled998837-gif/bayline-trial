"""SQL for the door registry."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.doors import Door, DoorDraft
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row


def _to_door(row: sqlite3.Row) -> Door:
    return Door(
        id=row["id"],
        facility_id=row["facility_id"],
        code=row["code"],
        kind=row["kind"],
        trailer_limit_ft=int(row["trailer_limit_ft"]),
        hazmat_allowed=bool(row["hazmat_allowed"]),
        status=row["status"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
    )


def insert(database: Database, draft: DoorDraft, *, moment: datetime) -> Door:
    """Store a validated door and return it with its new identifier."""

    identifier = new_id("dor", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO doors (id, facility_id, code, kind, trailer_limit_ft, hazmat_allowed, "
        "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)",
        (
            identifier,
            draft.facility_id,
            draft.code,
            draft.kind,
            draft.trailer_limit_ft,
            int(draft.hazmat_allowed),
            stamp,
            stamp,
        ),
    )
    return Door(
        id=identifier,
        facility_id=draft.facility_id,
        code=draft.code,
        kind=draft.kind,
        trailer_limit_ft=draft.trailer_limit_ft,
        hazmat_allowed=draft.hazmat_allowed,
        status="active",
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, door_id: str) -> Door:
    """Load one door by identifier."""

    row = database.query_one("SELECT * FROM doors WHERE id = ?", (door_id,))
    if row is None:
        raise NotFoundError(f"door {door_id} does not exist")
    return _to_door(row)


def find_by_code(database: Database, facility_id: str, code: str) -> Door | None:
    """Look a door up by the code painted on it at one facility."""

    row = database.query_one(
        "SELECT * FROM doors WHERE facility_id = ? AND code = ?", (facility_id, code)
    )
    return None if row is None else _to_door(row)


def list_for_facility(database: Database, facility_id: str) -> list[Door]:
    """Every door at a facility, ordered by code."""

    rows = database.query_all(
        "SELECT * FROM doors WHERE facility_id = ? ORDER BY code", (facility_id,)
    )
    return [_to_door(row) for row in rows]


def list_active(database: Database, facility_id: str) -> list[Door]:
    """Doors currently available for scheduling at a facility."""

    rows = database.query_all(
        "SELECT * FROM doors WHERE facility_id = ? AND status = 'active' ORDER BY code",
        (facility_id,),
    )
    return [_to_door(row) for row in rows]


def save(database: Database, door: Door, *, moment: datetime) -> Door:
    """Persist a changed door."""

    updated = Door(
        id=door.id,
        facility_id=door.facility_id,
        code=door.code,
        kind=door.kind,
        trailer_limit_ft=door.trailer_limit_ft,
        hazmat_allowed=door.hazmat_allowed,
        status=door.status,
        created_at=door.created_at,
        updated_at=moment,
    )
    cursor = database.execute(
        "UPDATE doors SET trailer_limit_ft = ?, hazmat_allowed = ?, status = ?, updated_at = ? "
        "WHERE id = ?",
        (
            updated.trailer_limit_ft,
            int(updated.hazmat_allowed),
            updated.status,
            format_instant(moment),
            updated.id,
        ),
    )
    require_row(cursor, entity="door", identifier=updated.id)
    return updated
