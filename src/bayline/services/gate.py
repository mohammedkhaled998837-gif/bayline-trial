"""Gate use cases: recording arrivals and departures, and reading visits."""

from __future__ import annotations

from datetime import datetime

from bayline.domain.appointments import Appointment
from bayline.domain.audit import draft_audit
from bayline.domain.gate import GateEvent, GateEventDraft, Visit, build_visits, draft_gate_event
from bayline.errors import ConflictError
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database

_ARRIVAL_ALLOWED_FROM = ("confirmed", "checked_in")
_DEPARTURE_ALLOWED_FROM = ("checked_in", "at_door")


def record_gate_event(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    trailer_number: object,
    kind: object,
    occurred_at: datetime,
    appointment_id: str | None = None,
    actor: object,
    moment: datetime | None = None,
) -> GateEvent:
    """Record one gate movement, keeping the visit sequence unambiguous."""

    draft = draft_gate_event(
        facility_id=facility_id,
        appointment_id=appointment_id,
        carrier_id=carrier_id,
        trailer_number=trailer_number,
        kind=kind,
        occurred_at=occurred_at,
    )
    occurred_moment = moment or utc_now()
    with database.transaction():
        repositories.facilities.get(database, facility_id)
        repositories.carriers.get(database, carrier_id)
        appointment = None
        if appointment_id is not None:
            appointment = repositories.appointments.get(database, appointment_id)
            _check_appointment_matches(appointment, draft)
            _check_appointment_status(appointment, draft.kind)
        existing = repositories.gate.list_for_trailer(database, facility_id, draft.trailer_number)
        candidate = _event_from_draft(draft, occurred_moment)
        build_visits([*existing, candidate])
        event = repositories.gate.insert(
            database, draft, actor=str(actor).strip(), moment=occurred_moment
        )
        repositories.audit.append(
            database,
            draft_audit(
                actor=actor,
                action=f"gate.{draft.kind}",
                entity_type="gate_event",
                entity_id=event.id,
                detail={
                    "facility_id": event.facility_id,
                    "appointment_id": event.appointment_id,
                    "trailer_number": event.trailer_number,
                    "occurred_at": event.occurred_at.isoformat(),
                },
            ),
            occurred_at=occurred_moment,
        )
    return event


def visits_in_window(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[Visit]:
    """Visits whose stay touches the window, with the arrivals that precede it.

    A trailer that arrived before the window and left inside it is one visit, and
    reading only the window's events would find a departure with no arrival in
    front of it. The trailers that appear in the window are looked up in full
    instead, so every visit is paired with the arrival it actually had.
    """

    inside = repositories.gate.list_for_facility(database, facility_id, start, end)
    trailers = sorted({event.trailer_number for event in inside})
    visits = build_visits(repositories.gate.list_for_trailers(database, facility_id, trailers))
    return [
        visit
        for visit in visits
        if visit.arrival_at < end and (visit.departure_at is None or visit.departure_at > start)
    ]


def list_visits(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[Visit]:
    """Visits at a facility whose stay falls inside the window."""

    repositories.facilities.get(database, facility_id)
    return visits_in_window(database, facility_id, start=start, end=end)


def list_gate_events(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[GateEvent]:
    """Every gate event at a facility inside the window."""

    return repositories.gate.list_for_facility(database, facility_id, start, end)


def _check_appointment_matches(appointment: Appointment, draft: GateEventDraft) -> None:
    if appointment.facility_id != draft.facility_id:
        raise ConflictError("appointment belongs to a different facility")
    if appointment.carrier_id != draft.carrier_id:
        raise ConflictError("appointment belongs to a different carrier")


def _check_appointment_status(appointment: Appointment, kind: str) -> None:
    status = appointment.status
    if kind == "arrival" and status not in _ARRIVAL_ALLOWED_FROM:
        raise ConflictError(
            f"appointment is {status}; an arrival can only be recorded for "
            f"{', '.join(_ARRIVAL_ALLOWED_FROM)}",
        )
    if kind == "departure" and status not in _DEPARTURE_ALLOWED_FROM:
        raise ConflictError(
            f"appointment is {status}; a departure can only be recorded for "
            f"{', '.join(_DEPARTURE_ALLOWED_FROM)}",
        )
    if kind == "correction":
        return
    if kind in ("yard_in", "yard_out"):
        allowed = (*_ARRIVAL_ALLOWED_FROM, *_DEPARTURE_ALLOWED_FROM)
        if status not in allowed:
            raise ConflictError(f"appointment is {status}; a yard move cannot be recorded for it")


def _event_from_draft(draft: GateEventDraft, moment: datetime) -> GateEvent:
    return GateEvent(
        id="gat_candidate",
        facility_id=draft.facility_id,
        appointment_id=draft.appointment_id,
        carrier_id=draft.carrier_id,
        trailer_number=draft.trailer_number,
        kind=draft.kind,
        occurred_at=draft.occurred_at,
        recorded_at=moment,
        actor="candidate",
    )
