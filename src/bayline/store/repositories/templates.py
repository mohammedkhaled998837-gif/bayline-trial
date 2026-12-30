"""SQL for recurring booking templates."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.templates import Template, TemplateDraft
from bayline.errors import NotFoundError
from bayline.store.db import Database


def _to_template(row: sqlite3.Row) -> Template:
    return Template(
        id=row["id"],
        facility_id=row["facility_id"],
        carrier_id=row["carrier_id"],
        door_id=row["door_id"],
        kind=row["kind"],
        weekday=int(row["weekday"]),
        start_minute=int(row["start_minute"]),
        duration_minutes=int(row["duration_minutes"]),
        status=row["status"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
    )


def insert(database: Database, draft: TemplateDraft, *, moment: datetime) -> Template:
    """Store a validated template and return it with its new identifier."""

    identifier = new_id("tpl", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO appointment_templates (id, facility_id, carrier_id, door_id, kind, weekday, "
        "start_minute, duration_minutes, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
        (
            identifier,
            draft.facility_id,
            draft.carrier_id,
            draft.door_id,
            draft.kind,
            draft.weekday,
            draft.start_minute,
            draft.duration_minutes,
            stamp,
            stamp,
        ),
    )
    return Template(
        id=identifier,
        facility_id=draft.facility_id,
        carrier_id=draft.carrier_id,
        door_id=draft.door_id,
        kind=draft.kind,
        weekday=draft.weekday,
        start_minute=draft.start_minute,
        duration_minutes=draft.duration_minutes,
        status="active",
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, template_id: str) -> Template:
    """Load one template or report it missing."""

    row = database.query_one("SELECT * FROM appointment_templates WHERE id = ?", (template_id,))
    if row is None:
        raise NotFoundError(f"template {template_id} does not exist")
    return _to_template(row)


def list_for_facility(
    database: Database, facility_id: str, *, status: str | None = None
) -> list[Template]:
    """Every template at a facility, optionally only one status."""

    sql = "SELECT * FROM appointment_templates WHERE facility_id = ?"
    parameters: list[object] = [facility_id]
    if status is not None:
        sql += " AND status = ?"
        parameters.append(status)
    rows = database.query_all(sql + " ORDER BY weekday, start_minute, id", tuple(parameters))
    return [_to_template(row) for row in rows]


def save(database: Database, template: Template, *, moment: datetime) -> Template:
    """Persist a changed template."""

    database.execute(
        "UPDATE appointment_templates SET door_id = ?, kind = ?, weekday = ?, start_minute = ?, "
        "duration_minutes = ?, status = ?, updated_at = ? WHERE id = ?",
        (
            template.door_id,
            template.kind,
            template.weekday,
            template.start_minute,
            template.duration_minutes,
            template.status,
            format_instant(moment),
            template.id,
        ),
    )
    return template
