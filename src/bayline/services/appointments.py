"""Appointment use cases: booking, rescheduling and lifecycle moves."""

from __future__ import annotations

from datetime import datetime

from bayline.domain.appointments import (
    APPOINTMENT_STATUSES,
    Appointment,
    draft_appointment,
    transition,
)
from bayline.errors import ConflictError, validation_failure
from bayline.services import accounts, appointment_rules, appointment_sweep
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.services.hours import require_open
from bayline.store import repositories
from bayline.store.db import Database


def create_appointment(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    kind: object,
    window_start: datetime,
    window_end: datetime,
    door_id: str | None = None,
    shipment_id: str | None = None,
    trailer_length_ft: object = None,
    actor: object,
    moment: datetime | None = None,
    allow_past: bool = False,
) -> Appointment:
    """Book a trailer into a door, refusing every documented collision."""

    draft = draft_appointment(
        facility_id=facility_id,
        door_id=door_id,
        carrier_id=carrier_id,
        shipment_id=shipment_id,
        kind=kind,
        window_start=window_start,
        window_end=window_end,
        trailer_length_ft=trailer_length_ft,
    )
    occurred_at = moment or utc_now()
    if not allow_past and draft.window.end <= occurred_at:
        raise validation_failure("window", "is entirely in the past")
    with database.transaction():
        repositories.facilities.get(database, facility_id)
        accounts.require_active_carrier(database, carrier_id)
        appointment_rules.check_door(database, draft)
        appointment_rules.check_shipment(database, draft)
        require_open(database, facility_id, start=draft.window.start, end=draft.window.end)
        candidate = appointment_rules.candidate(draft, occurred_at)
        appointment_rules.refuse_door_collisions(database, candidate)
        appointment_rules.refuse_carrier_collisions(database, candidate)
        appointment = repositories.appointments.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="appointment.create",
            entity_type="appointment",
            entity_id=appointment.id,
            detail={
                "facility_id": appointment.facility_id,
                "door_id": appointment.door_id,
                "carrier_id": appointment.carrier_id,
                "kind": appointment.kind,
                "window_start": appointment.window_start.isoformat(),
                "window_end": appointment.window_end.isoformat(),
            },
            occurred_at=occurred_at,
        )
    return appointment


def reschedule_appointment(
    database: Database,
    appointment_id: str,
    *,
    window_start: datetime,
    window_end: datetime,
    door_id: str | None = None,
    actor: object,
    moment: datetime | None = None,
) -> Appointment:
    """Move a live appointment to a new window, or a new door, or both."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.appointments.get(database, appointment_id)
        if not current.is_live:
            raise ConflictError(
                f"appointment {current.id} is {current.status} and can no longer be moved",
            )
        draft = draft_appointment(
            facility_id=current.facility_id,
            door_id=current.door_id if door_id is None else door_id,
            carrier_id=current.carrier_id,
            shipment_id=current.shipment_id,
            kind=current.kind,
            window_start=window_start,
            window_end=window_end,
        )
        appointment_rules.check_door(database, draft)
        require_open(database, current.facility_id, start=draft.window.start, end=draft.window.end)
        candidate = appointment_rules.candidate(draft, occurred_at, identifier=current.id)
        appointment_rules.refuse_door_collisions(database, candidate)
        appointment_rules.refuse_carrier_collisions(database, candidate)
        moved = Appointment(
            id=current.id,
            facility_id=current.facility_id,
            door_id=draft.door_id,
            carrier_id=current.carrier_id,
            shipment_id=current.shipment_id,
            kind=current.kind,
            window_start=draft.window.start,
            window_end=draft.window.end,
            status=current.status,
            created_at=current.created_at,
            updated_at=occurred_at,
        )
        saved = repositories.appointments.save(database, moved, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="appointment.reschedule",
            entity_type="appointment",
            entity_id=saved.id,
            detail={
                "before": {
                    "door_id": current.door_id,
                    "window_start": current.window_start.isoformat(),
                    "window_end": current.window_end.isoformat(),
                },
                "after": {
                    "door_id": saved.door_id,
                    "window_start": saved.window_start.isoformat(),
                    "window_end": saved.window_end.isoformat(),
                },
            },
            occurred_at=occurred_at,
        )
    return saved


def advance_appointment(
    database: Database,
    appointment_id: str,
    *,
    status: object,
    actor: object,
    moment: datetime | None = None,
) -> Appointment:
    """Move an appointment along its lifecycle, auditing the move."""

    if status not in APPOINTMENT_STATUSES:
        raise validation_failure("status", f"must be one of {', '.join(APPOINTMENT_STATUSES)}")
    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.appointments.get(database, appointment_id)
        moved = transition(current, str(status), moment=occurred_at)
        saved = repositories.appointments.save(database, moved, moment=occurred_at)
        appointment_sweep.record_status_change(
            database, saved, current.status, actor=actor, occurred_at=occurred_at
        )
    return saved


def list_schedule(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[Appointment]:
    """Every appointment at a facility overlapping the window."""

    repositories.facilities.get(database, facility_id)
    return repositories.appointments.list_for_facility(database, facility_id, start, end)
