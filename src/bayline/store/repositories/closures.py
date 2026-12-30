"""SQL for the days a facility is shut."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.closures import Closure, ClosureDraft, parse_day
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database


def _to_closure(row: sqlite3.Row) -> Closure:
    return Closure(
        id=row["id"],
        facility_id=row["facility_id"],
        day=parse_day(row["day"]),
        reason=row["reason"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
    )


def insert(database: Database, draft: ClosureDraft, *, moment: datetime) -> Closure:
    """Store a validated closure and return it with its new identifier."""

    identifier = new_id("clo", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO facility_closures (id, facility_id, day, reason, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (identifier, draft.facility_id, draft.day.isoformat(), draft.reason, stamp, stamp),
    )
    return Closure(
        id=identifier,
        facility_id=draft.facility_id,
        day=draft.day,
        reason=draft.reason,
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, closure_id: str) -> Closure:
    """Load one closure, refusing an unknown identifier loudly."""

    row = database.query_one("SELECT * FROM facility_closures WHERE id = ?", (closure_id,))
    if row is None:
        raise NotFoundError(f"closure {closure_id} does not exist")
    return _to_closure(row)


def find_day(database: Database, facility_id: str, day: date) -> Closure | None:
    """The closure for one facility and day, when there is one."""

    row = database.query_one(
        "SELECT * FROM facility_closures WHERE facility_id = ? AND day = ?",
        (facility_id, day.isoformat()),
    )
    return None if row is None else _to_closure(row)


def list_for_facility(
    database: Database, facility_id: str, *, start: date | None = None, end: date | None = None
) -> list[Closure]:
    """Closures at one facility, oldest first, optionally inside a day range."""

    first = None if start is None else start.isoformat()
    last = None if end is None else end.isoformat()
    rows = database.query_all(
        "SELECT * FROM facility_closures WHERE facility_id = ? "
        "AND (? IS NULL OR day >= ?) AND (? IS NULL OR day <= ?) ORDER BY day",
        (facility_id, first, first, last, last),
    )
    return [_to_closure(row) for row in rows]


def delete(database: Database, closure_id: str) -> None:
    """Remove one closure; the day is open again from the next check on."""

    database.execute("DELETE FROM facility_closures WHERE id = ?", (closure_id,))
