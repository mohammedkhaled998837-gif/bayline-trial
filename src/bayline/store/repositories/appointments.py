"""SQL for dock appointments.

Overlap questions are answered by the database, never by loading a facility's
whole schedule into Python: the query is bounded by the candidate window and
uses the (door_id, window_start) and (facility_id, window_start) indexes.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.appointments import LIVE_STATUSES, Appointment, AppointmentDraft
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row

_LIVE_PLACEHOLDERS = ",".join("?" for _ in LIVE_STATUSES)


def _to_appointment(row: sqlite3.Row) -> Appointment:
    return Appointment(
        id=row["id"],
        facility_id=row["facility_id"],
        door_id=row["door_id"],
        carrier_id=row["carrier_id"],
        shipment_id=row["shipment_id"],
        kind=row["kind"],
        window_start=parse_instant(row["window_start"]),
        window_end=parse_instant(row["window_end"]),
        status=row["status"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
    )


def insert(
    database: Database, draft: AppointmentDraft, *, moment: datetime, status: str = "requested"
) -> Appointment:
    """Store a validated appointment."""

    identifier = new_id("apt", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO appointments (id, facility_id, door_id, carrier_id, shipment_id, kind, "
        "window_start, window_end, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            identifier,
            draft.facility_id,
            draft.door_id,
            draft.carrier_id,
            draft.shipment_id,
            draft.kind,
            format_instant(draft.window.start),
            format_instant(draft.window.end),
            status,
            stamp,
            stamp,
        ),
    )
    return Appointment(
        id=identifier,
        facility_id=draft.facility_id,
        door_id=draft.door_id,
        carrier_id=draft.carrier_id,
        shipment_id=draft.shipment_id,
        kind=draft.kind,
        window_start=draft.window.start,
        window_end=draft.window.end,
        status=status,
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, appointment_id: str) -> Appointment:
    """Load one appointment by identifier."""

    row = database.query_one("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
    if row is None:
        raise NotFoundError(f"appointment {appointment_id} does not exist")
    return _to_appointment(row)


def live_on_door(
    database: Database, door_id: str, start: datetime, end: datetime
) -> list[Appointment]:
    """Live appointments on one door that overlap ``[start, end)``."""

    rows = database.query_all(
        # Only the '?' placeholders are assembled here; every value is bound.
        "SELECT * FROM appointments WHERE door_id = ? AND status IN ("
        + _LIVE_PLACEHOLDERS
        + ") AND window_start < ? AND window_end > ? ORDER BY window_start",
        (door_id, *LIVE_STATUSES, format_instant(end), format_instant(start)),
    )
    return [_to_appointment(row) for row in rows]


def live_for_carrier(
    database: Database, facility_id: str, carrier_id: str, start: datetime, end: datetime
) -> list[Appointment]:
    """Live bookings for one carrier at a facility that overlap the window."""

    rows = database.query_all(
        # Only the '?' placeholders are assembled here; every value is bound.
        "SELECT * FROM appointments WHERE facility_id = ? AND carrier_id = ? "
        "AND status IN ("
        + _LIVE_PLACEHOLDERS
        + ") AND window_start < ? AND window_end > ? ORDER BY window_start",
        (
            facility_id,
            carrier_id,
            *LIVE_STATUSES,
            format_instant(end),
            format_instant(start),
        ),
    )
    return [_to_appointment(row) for row in rows]


def list_for_carrier(
    database: Database, carrier_id: str, start: datetime, end: datetime
) -> list[Appointment]:
    """Every appointment for one carrier overlapping a window, in time order."""

    rows = database.query_all(
        "SELECT * FROM appointments WHERE carrier_id = ? AND window_start < ? AND window_end > ? "
        "ORDER BY window_start",
        (carrier_id, format_instant(end), format_instant(start)),
    )
    return [_to_appointment(row) for row in rows]


def list_for_shipment(database: Database, shipment_id: str) -> list[Appointment]:
    """Every appointment booked against one shipment, in time order."""

    rows = database.query_all(
        "SELECT * FROM appointments WHERE shipment_id = ? ORDER BY window_start",
        (shipment_id,),
    )
    return [_to_appointment(row) for row in rows]


def list_for_facility(
    database: Database, facility_id: str, start: datetime, end: datetime
) -> list[Appointment]:
    """Every appointment at a facility overlapping the window, ordered by start."""

    rows = database.query_all(
        "SELECT * FROM appointments WHERE facility_id = ? AND window_start < ? AND window_end > ? "
        "ORDER BY window_start, door_id",
        (facility_id, format_instant(end), format_instant(start)),
    )
    return [_to_appointment(row) for row in rows]


def list_for_door(
    database: Database, door_id: str, start: datetime, end: datetime
) -> list[Appointment]:
    """Every appointment on one door overlapping the window."""

    rows = database.query_all(
        "SELECT * FROM appointments WHERE door_id = ? AND window_start < ? AND window_end > ? "
        "ORDER BY window_start",
        (door_id, format_instant(end), format_instant(start)),
    )
    return [_to_appointment(row) for row in rows]


def save(database: Database, appointment: Appointment, *, moment: datetime) -> Appointment:
    """Persist a changed appointment and return it stamped with the update instant."""

    updated = Appointment(
        id=appointment.id,
        facility_id=appointment.facility_id,
        door_id=appointment.door_id,
        carrier_id=appointment.carrier_id,
        shipment_id=appointment.shipment_id,
        kind=appointment.kind,
        window_start=appointment.window_start,
        window_end=appointment.window_end,
        status=appointment.status,
        created_at=appointment.created_at,
        updated_at=moment,
    )
    cursor = database.execute(
        "UPDATE appointments SET door_id = ?, window_start = ?, window_end = ?, status = ?, "
        "updated_at = ? WHERE id = ?",
        (
            updated.door_id,
            format_instant(updated.window_start),
            format_instant(updated.window_end),
            updated.status,
            format_instant(moment),
            updated.id,
        ),
    )
    require_row(cursor, entity="appointment", identifier=updated.id)
    return updated


def list_overdue_confirmed(
    database: Database, facility_id: str, *, before: datetime
) -> list[Appointment]:
    """Confirmed appointments whose window has ended with no recorded arrival."""

    rows = database.query_all(
        "SELECT * FROM appointments AS appointment "
        "WHERE appointment.facility_id = ? AND appointment.status = 'confirmed' "
        "AND appointment.window_end < ? "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM gate_events AS event "
        "  WHERE event.appointment_id = appointment.id AND event.kind = 'arrival') "
        "ORDER BY appointment.window_start",
        (facility_id, format_instant(before)),
    )
    return [_to_appointment(row) for row in rows]
