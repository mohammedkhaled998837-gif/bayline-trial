"""Booking rules: door collisions, carrier collisions and lifecycle."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from tests.support import make_carrier, make_door, make_facility, make_shipment

from bayline.domain.appointments import Appointment, can_transition, door_fits, transition
from bayline.errors import ConflictError, TransitionError, ValidationError
from bayline.services.appointment_sweep import sweep_no_shows
from bayline.services.appointments import (
    advance_appointment,
    create_appointment,
    list_schedule,
    reschedule_appointment,
)
from bayline.services.carriers import create_carrier
from bayline.store import repositories
from bayline.store.db import Database


@pytest.fixture()
def site(database: Database, moment: datetime) -> dict[str, str]:
    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    other = create_carrier(database, code="BETA", name="Beta", actor="amira", moment=moment)
    dock_id = make_door(database, facility.id, moment)
    yard_id = make_door(database, facility.id, moment, code="YARD-1", kind="yard")
    return {
        "facility": facility.id,
        "carrier": carrier.id,
        "other_carrier": other.id,
        "dock": dock_id,
        "yard": yard_id,
    }


def _book(
    database: Database,
    site: dict[str, str],
    moment: datetime,
    **changes: object,
) -> Appointment:
    arguments: dict[str, object] = {
        "facility_id": site["facility"],
        "carrier_id": site["carrier"],
        "kind": "live",
        "door_id": site["dock"],
        "window_start": moment + timedelta(hours=2),
        "window_end": moment + timedelta(hours=3),
        "actor": "amira",
        "moment": moment,
    }
    arguments.update(changes)
    return create_appointment(database, **arguments)  # type: ignore[arg-type]


def _sweep(
    database: Database,
    site: dict[str, str],
    moment: datetime,
    *,
    hours: int = 4,
    dry_run: bool = False,
) -> list[Appointment]:
    """Sweep the scenario facility for no-shows at a fixed offset from ``moment``."""

    return sweep_no_shows(
        database,
        site["facility"],
        as_of=moment + timedelta(hours=hours),
        actor="amira",
        moment=moment,
        dry_run=dry_run,
    )


def _confirm(database: Database, appointment_id: str, moment: datetime) -> None:
    """Confirm a booking in the scenario."""

    advance_appointment(database, appointment_id, status="confirmed", actor="amira", moment=moment)


def test_booking_creates_a_requested_appointment(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    appointment = _book(database, site, moment)

    assert appointment.status == "requested"
    assert repositories.appointments.get(database, appointment.id) == appointment
    entries = repositories.audit.list_for_entity(database, "appointment", appointment.id)
    assert entries[0].action == "appointment.create"


def test_a_door_cannot_hold_two_overlapping_live_appointments(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    _book(database, site, moment)

    with pytest.raises(ConflictError) as raised:
        _book(
            database,
            site,
            moment,
            carrier_id=site["other_carrier"],
            window_start=moment + timedelta(hours=2, minutes=30),
            window_end=moment + timedelta(hours=3, minutes=30),
        )

    assert "already booked" in raised.value.message


def test_adjacent_appointments_on_one_door_are_allowed(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    _book(database, site, moment)
    second = _book(
        database,
        site,
        moment,
        carrier_id=site["other_carrier"],
        window_start=moment + timedelta(hours=3),
        window_end=moment + timedelta(hours=4),
    )

    assert second.status == "requested"


def test_a_carrier_cannot_be_booked_twice_at_once(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    _book(database, site, moment)

    with pytest.raises(ConflictError) as raised:
        _book(
            database,
            site,
            moment,
            door_id=site["yard"],
            kind="drop",
            window_start=moment + timedelta(hours=2, minutes=15),
            window_end=moment + timedelta(hours=3),
        )

    assert "carrier already has appointment" in raised.value.message


def test_a_window_entirely_in_the_past_is_refused(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    with pytest.raises(ValidationError) as raised:
        _book(
            database,
            site,
            moment,
            window_start=moment - timedelta(hours=3),
            window_end=moment - timedelta(hours=2),
        )

    assert raised.value.details[0].field == "window"


def test_a_past_window_can_be_recorded_explicitly(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    appointment = _book(
        database,
        site,
        moment,
        window_start=moment - timedelta(hours=3),
        window_end=moment - timedelta(hours=2),
        allow_past=True,
    )

    assert appointment.status == "requested"


def test_a_live_visit_cannot_use_a_yard_position(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    with pytest.raises(ConflictError):
        _book(database, site, moment, door_id=site["yard"], kind="live")


def test_a_drop_visit_can_use_a_yard_position(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    appointment = _book(database, site, moment, door_id=site["yard"], kind="drop")

    assert appointment.door_id == site["yard"]


def test_an_inactive_carrier_cannot_be_booked(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    from bayline.services.carriers import change_carrier_status

    change_carrier_status(
        database, site["carrier"], status="inactive", actor="amira", moment=moment
    )

    with pytest.raises(ConflictError):
        _book(database, site, moment)


def test_a_shipment_from_another_carrier_is_refused(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    shipment_id = make_shipment(database, site["facility"], site["other_carrier"], moment)

    with pytest.raises(ConflictError):
        _book(database, site, moment, shipment_id=shipment_id)


def test_lifecycle_moves_are_audited(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    appointment = _book(database, site, moment)

    for status in ("confirmed", "checked_in", "at_door", "completed"):
        appointment = advance_appointment(
            database, appointment.id, status=status, actor="amira", moment=moment
        )

    assert appointment.status == "completed"
    entries = repositories.audit.list_for_entity(database, "appointment", appointment.id)
    assert [entry.action for entry in entries] == [
        "appointment.create",
        "appointment.status",
        "appointment.status",
        "appointment.status",
        "appointment.status",
    ]
    assert entries[-1].detail == {"before": "at_door", "after": "completed"}


def test_an_illegal_move_is_refused(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    appointment = _book(database, site, moment)

    with pytest.raises(TransitionError):
        advance_appointment(
            database, appointment.id, status="completed", actor="amira", moment=moment
        )


def test_reschedule_moves_the_window_and_checks_collisions(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    first = _book(database, site, moment)
    second = _book(
        database,
        site,
        moment,
        carrier_id=site["other_carrier"],
        window_start=moment + timedelta(hours=5),
        window_end=moment + timedelta(hours=6),
    )

    with pytest.raises(ConflictError):
        reschedule_appointment(
            database,
            second.id,
            window_start=moment + timedelta(hours=2, minutes=30),
            window_end=moment + timedelta(hours=3, minutes=30),
            actor="amira",
            moment=moment,
        )

    moved = reschedule_appointment(
        database,
        second.id,
        window_start=moment + timedelta(hours=3),
        window_end=moment + timedelta(hours=4),
        actor="amira",
        moment=moment,
    )

    assert moved.window_start == moment + timedelta(hours=3)
    assert first.window_end == moment + timedelta(hours=3)


def test_a_completed_appointment_cannot_be_moved(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    appointment = _book(database, site, moment)
    for status in ("confirmed", "checked_in", "at_door", "completed"):
        appointment = advance_appointment(
            database, appointment.id, status=status, actor="amira", moment=moment
        )

    with pytest.raises(ConflictError):
        reschedule_appointment(
            database,
            appointment.id,
            window_start=moment + timedelta(hours=8),
            window_end=moment + timedelta(hours=9),
            actor="amira",
            moment=moment,
        )


def test_schedule_lists_only_the_requested_window(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    inside = _book(database, site, moment)
    outside = _book(
        database,
        site,
        moment,
        carrier_id=site["other_carrier"],
        window_start=moment + timedelta(days=1),
        window_end=moment + timedelta(days=1, hours=1),
    )

    listed = list_schedule(
        database,
        site["facility"],
        start=moment,
        end=moment + timedelta(hours=6),
    )

    assert [appointment.id for appointment in listed] == [inside.id]
    assert outside.id not in {appointment.id for appointment in listed}


def test_transition_table_and_door_fit_rules() -> None:
    assert can_transition("requested", "confirmed")
    assert not can_transition("completed", "requested")
    assert door_fits("drop", "yard")
    assert not door_fits("live", "yard")
    assert door_fits("pickup", "dock")


def test_transition_refuses_a_final_status(moment: datetime) -> None:
    appointment = Appointment(
        id="apt_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        facility_id="fac_a",
        door_id=None,
        carrier_id="car_b",
        shipment_id=None,
        kind="live",
        window_start=moment,
        window_end=moment + timedelta(hours=1),
        status="cancelled",
        created_at=moment,
        updated_at=moment,
    )

    with pytest.raises(TransitionError) as raised:
        transition(appointment, "confirmed", moment=moment)

    assert "final" in raised.value.message


def test_sweep_marks_overdue_bookings_as_no_shows(
    database: Database, site: dict[str, str], moment: datetime
) -> None:

    overdue = _book(
        database,
        site,
        moment,
        carrier_id=site["other_carrier"],
        window_start=moment + timedelta(hours=2),
        window_end=moment + timedelta(hours=3),
    )
    _confirm(database, overdue.id, moment)

    marked = _sweep(database, site, moment)

    assert [appointment.id for appointment in marked] == [overdue.id]
    assert marked[0].status == "no_show"
    entries = repositories.audit.list_for_entity(database, "appointment", overdue.id)
    assert entries[-1].detail == {
        "before": "confirmed",
        "after": "no_show",
        "reason": "sweep",
    }


def test_sweep_leaves_a_trailer_that_arrived_alone(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    from bayline.services.gate import record_gate_event

    booking = _book(database, site, moment)
    advance_appointment(database, booking.id, status="confirmed", actor="amira", moment=moment)
    advance_appointment(database, booking.id, status="checked_in", actor="amira", moment=moment)
    record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number="TRL-1",
        kind="arrival",
        occurred_at=moment + timedelta(hours=2),
        appointment_id=booking.id,
        actor="gate",
        moment=moment,
    )

    marked = _sweep(database, site, moment, hours=6)

    assert marked == []


def test_a_dry_run_sweep_changes_nothing(
    database: Database, site: dict[str, str], moment: datetime
) -> None:

    overdue = _book(database, site, moment)
    _confirm(database, overdue.id, moment)

    candidates = _sweep(database, site, moment, dry_run=True)

    assert [appointment.id for appointment in candidates] == [overdue.id]
    assert repositories.appointments.get(database, overdue.id).status == "confirmed"
