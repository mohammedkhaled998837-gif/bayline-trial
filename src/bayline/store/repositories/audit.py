"""SQL for the append-only audit trail."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.audit import AuditDraft, AuditEntry
from bayline.store.db import Database


def _to_entry(row: sqlite3.Row) -> AuditEntry:
    return AuditEntry(
        sequence=int(row["sequence"]),
        occurred_at=parse_instant(row["occurred_at"]),
        actor=row["actor"],
        action=row["action"],
        entity_type=row["entity_type"],
        entity_id=row["entity_id"],
        detail=json.loads(row["detail"]),
    )


def append(database: Database, draft: AuditDraft, *, occurred_at: datetime) -> AuditEntry:
    """Record one mutation and return the stored entry."""

    cursor = database.execute(
        "INSERT INTO audit_log (occurred_at, actor, action, entity_type, entity_id, detail) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            format_instant(occurred_at),
            draft.actor,
            draft.action,
            draft.entity_type,
            draft.entity_id,
            draft.detail_json(),
        ),
    )
    return AuditEntry(
        sequence=int(cursor.lastrowid or 0),
        occurred_at=occurred_at,
        actor=draft.actor,
        action=draft.action,
        entity_type=draft.entity_type,
        entity_id=draft.entity_id,
        detail=dict(draft.detail),
    )


def list_for_entity(database: Database, entity_type: str, entity_id: str) -> list[AuditEntry]:
    """Every recorded mutation of one record, oldest first."""

    rows = database.query_all(
        "SELECT * FROM audit_log WHERE entity_type = ? AND entity_id = ? ORDER BY sequence",
        (entity_type, entity_id),
    )
    return [_to_entry(row) for row in rows]


def list_recent(database: Database, limit: int) -> list[AuditEntry]:
    """The most recent mutations across every entity, newest first."""

    rows = database.query_all(
        "SELECT * FROM audit_log ORDER BY sequence DESC LIMIT ?",
        (limit,),
    )
    return [_to_entry(row) for row in rows]
