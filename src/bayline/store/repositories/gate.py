"""SQL for gate events."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.gate import GateEvent, GateEventDraft
from bayline.domain.ids import new_id
from bayline.store.db import Database


def _to_event(row: sqlite3.Row) -> GateEvent:
    return GateEvent(
        id=row["id"],
        facility_id=row["facility_id"],
        appointment_id=row["appointment_id"],
        carrier_id=row["carrier_id"],
        trailer_number=row["trailer_number"],
        kind=row["kind"],
        occurred_at=parse_instant(row["occurred_at"]),
        recorded_at=parse_instant(row["recorded_at"]),
        actor=row["actor"],
    )


def insert(database: Database, draft: GateEventDraft, *, actor: str, moment: datetime) -> GateEvent:
    """Store one gate event."""

    identifier = new_id("gat", moment=moment)
    database.execute(
        "INSERT INTO gate_events (id, facility_id, appointment_id, carrier_id, trailer_number, "
        "kind, occurred_at, recorded_at, actor) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            draft.facility_id,
            draft.appointment_id,
            draft.carrier_id,
            draft.trailer_number,
            draft.kind,
            format_instant(draft.occurred_at),
            format_instant(moment),
            actor,
        ),
    )
    return GateEvent(
        id=identifier,
        facility_id=draft.facility_id,
        appointment_id=draft.appointment_id,
        carrier_id=draft.carrier_id,
        trailer_number=draft.trailer_number,
        kind=draft.kind,
        occurred_at=draft.occurred_at,
        recorded_at=moment,
        actor=actor,
    )


def list_for_facility(
    database: Database, facility_id: str, start: datetime, end: datetime
) -> list[GateEvent]:
    """Every gate event at a facility inside the window, oldest first."""

    rows = database.query_all(
        "SELECT * FROM gate_events WHERE facility_id = ? AND occurred_at >= ? AND occurred_at < ? "
        "ORDER BY occurred_at, id",
        (facility_id, format_instant(start), format_instant(end)),
    )
    return [_to_event(row) for row in rows]


def list_for_trailer(database: Database, facility_id: str, trailer_number: str) -> list[GateEvent]:
    """Every gate event for one trailer at a facility, oldest first."""

    rows = database.query_all(
        "SELECT * FROM gate_events WHERE facility_id = ? AND trailer_number = ? "
        "ORDER BY occurred_at, id",
        (facility_id, trailer_number),
    )
    return [_to_event(row) for row in rows]


def list_for_appointment(database: Database, appointment_id: str) -> list[GateEvent]:
    """Every gate event recorded against one appointment."""

    rows = database.query_all(
        "SELECT * FROM gate_events WHERE appointment_id = ? ORDER BY occurred_at, id",
        (appointment_id,),
    )
    return [_to_event(row) for row in rows]


def list_for_carrier(
    database: Database, facility_id: str, carrier_id: str, start: datetime, end: datetime
) -> list[GateEvent]:
    """Every gate event for one carrier inside the window, oldest first."""

    rows = database.query_all(
        "SELECT * FROM gate_events WHERE facility_id = ? AND carrier_id = ? "
        "AND occurred_at >= ? AND occurred_at < ? ORDER BY occurred_at, id",
        (facility_id, carrier_id, format_instant(start), format_instant(end)),
    )
    return [_to_event(row) for row in rows]


def list_for_trailers(database: Database, facility_id: str, trailers: list[str]) -> list[GateEvent]:
    """Every gate event for a set of trailers, oldest first."""

    if not trailers:
        return []
    placeholders = ",".join("?" for _ in trailers)
    rows = database.query_all(
        # Only the '?' placeholders are assembled here; every value is bound.
        "SELECT * FROM gate_events WHERE facility_id = ? AND trailer_number IN ("
        + placeholders
        + ") ORDER BY occurred_at, id",
        (facility_id, *trailers),
    )
    return [_to_event(row) for row in rows]
