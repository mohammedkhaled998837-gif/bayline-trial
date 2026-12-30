"""Gate event recording and visit pairing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import confirmed_appointment, make_carrier, make_door, make_facility

from bayline.domain.gate import GateEvent, Visit, build_visits, draft_gate_event
from bayline.errors import ConflictError, ValidationError
from bayline.services.appointments import (
    advance_appointment,
    create_appointment,
)
from bayline.services.gate import list_gate_events, list_visits, record_gate_event
from bayline.store import repositories
from bayline.store.db import Database


@pytest.fixture()
def site(database: Database, moment: datetime) -> dict[str, str]:
    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    dock_id = make_door(database, facility.id, moment)
    appointment = confirmed_appointment(
        database,
        {"facility": facility.id, "carrier": carrier.id, "door": dock_id},
        moment,
    )
    return {
        "facility": facility.id,
        "carrier": carrier.id,
        "door": dock_id,
        "appointment": appointment.id,
    }


def _event(**changes: object) -> GateEvent:
    base: dict[str, object] = {
        "id": "gat_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        "facility_id": "fac_a",
        "appointment_id": None,
        "carrier_id": "car_b",
        "trailer_number": "TRL-1",
        "kind": "arrival",
        "occurred_at": datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc),
        "recorded_at": datetime(2026, 3, 2, 8, 1, tzinfo=timezone.utc),
        "actor": "gate",
    }
    base.update(changes)
    return GateEvent(**base)  # type: ignore[arg-type]


def test_draft_gate_event_normalises_the_trailer_number() -> None:
    draft = draft_gate_event(
        facility_id="fac_a",
        appointment_id=None,
        carrier_id="car_b",
        trailer_number=" trl-9 ",
        kind="arrival",
        occurred_at=datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc),
    )

    assert draft.trailer_number == "TRL-9"


def test_draft_gate_event_refuses_an_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        draft_gate_event(
            facility_id="fac_a",
            appointment_id=None,
            carrier_id="car_b",
            trailer_number="TRL-9",
            kind="check_in",
            occurred_at=datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc),
        )


def test_arrival_and_departure_pair_into_one_visit() -> None:
    arrival = _event(kind="arrival")
    departure = _event(
        id="gat_second",
        kind="departure",
        occurred_at=arrival.occurred_at + timedelta(hours=3),
    )

    visits = build_visits([arrival, departure])

    assert len(visits) == 1
    assert visits[0].is_open is False
    assert visits[0].dwell_minutes(as_of=departure.occurred_at) == 180


def test_an_unclosed_visit_stays_open() -> None:
    visits = build_visits([_event(kind="arrival")])

    assert visits[0].is_open
    assert visits[0].dwell_minutes(as_of=visits[0].arrival_at + timedelta(minutes=45)) == 45


def test_a_departure_without_arrival_is_refused() -> None:
    with pytest.raises(ConflictError):
        build_visits([_event(kind="departure")])


def test_two_arrivals_for_one_trailer_are_refused() -> None:
    first = _event(kind="arrival")
    second = _event(
        id="gat_second", kind="arrival", occurred_at=first.occurred_at + timedelta(minutes=30)
    )

    with pytest.raises(ConflictError):
        build_visits([first, second])


def test_yard_moves_outside_a_visit_are_refused() -> None:
    with pytest.raises(ConflictError):
        build_visits([_event(kind="yard_in")])


def test_yard_moves_inside_a_visit_do_not_change_dwell() -> None:
    arrival = _event(kind="arrival")
    yard_in = _event(
        id="gat_2", kind="yard_in", occurred_at=arrival.occurred_at + timedelta(minutes=10)
    )
    yard_out = _event(
        id="gat_3", kind="yard_out", occurred_at=arrival.occurred_at + timedelta(minutes=20)
    )
    departure = _event(
        id="gat_4", kind="departure", occurred_at=arrival.occurred_at + timedelta(hours=2)
    )

    visits = build_visits([arrival, yard_in, yard_out, departure])

    assert visits[0].dwell_minutes(as_of=departure.occurred_at) == 120


def test_visit_dwell_refuses_an_instant_before_arrival() -> None:
    visit = Visit(
        trailer_number="TRL-1",
        facility_id="fac_a",
        carrier_id="car_b",
        appointment_id=None,
        arrival_at=datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc),
        departure_at=None,
    )

    with pytest.raises(ValidationError):
        visit.dwell_minutes(as_of=datetime(2026, 3, 2, 7, 0, tzinfo=timezone.utc))


def test_recording_events_through_the_service_builds_a_visit(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    arrival = record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number="trl-1",
        kind="arrival",
        occurred_at=moment + timedelta(hours=1),
        appointment_id=site["appointment"],
        actor="gate",
        moment=moment,
    )
    advance_appointment(
        database, site["appointment"], status="checked_in", actor="amira", moment=moment
    )
    record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number="TRL-1",
        kind="departure",
        occurred_at=moment + timedelta(hours=4),
        appointment_id=site["appointment"],
        actor="gate",
        moment=moment,
    )

    visits = list_visits(
        database,
        site["facility"],
        start=moment,
        end=moment + timedelta(days=1),
    )

    assert len(visits) == 1
    assert visits[0].dwell_minutes(as_of=moment + timedelta(days=1)) == 180
    entries = repositories.audit.list_for_entity(database, "gate_event", arrival.id)
    assert entries[0].action == "gate.arrival"


def test_an_arrival_for_a_requested_appointment_is_refused(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    pending = create_appointment(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        kind="live",
        window_start=moment + timedelta(days=2),
        window_end=moment + timedelta(days=2, hours=1),
        actor="amira",
        moment=moment,
    )

    with pytest.raises(ConflictError):
        record_gate_event(
            database,
            facility_id=site["facility"],
            carrier_id=site["carrier"],
            trailer_number="TRL-2",
            kind="arrival",
            occurred_at=moment + timedelta(days=2, minutes=5),
            appointment_id=pending.id,
            actor="gate",
            moment=moment,
        )


def test_gate_events_are_listed_in_time_order(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    for offset, kind in ((3, "arrival"), (5, "departure")):
        record_gate_event(
            database,
            facility_id=site["facility"],
            carrier_id=site["carrier"],
            trailer_number="TRL-1",
            kind=kind,
            occurred_at=moment + timedelta(hours=offset),
            actor="gate",
            moment=moment,
        )

    events = list_gate_events(
        database, site["facility"], start=moment, end=moment + timedelta(days=1)
    )

    assert [event.kind for event in events] == ["arrival", "departure"]


def _stay(database: Database, site: dict[str, str], moment: datetime) -> None:
    """An arrival and a departure, the way a normal visit is recorded."""

    advance_appointment(
        database, site["appointment"], status="checked_in", actor="amira", moment=moment
    )
    for kind, at in (
        ("arrival", moment + timedelta(hours=1)),
        ("departure", moment + timedelta(hours=27)),
    ):
        record_gate_event(
            database,
            facility_id=site["facility"],
            carrier_id=site["carrier"],
            trailer_number="TRL-1",
            kind=kind,
            occurred_at=at,
            appointment_id=site["appointment"],
            actor="amira",
            moment=at,
        )


def _correct(database: Database, site: dict[str, str], at: datetime, *, moment: datetime) -> None:
    """Record a correction for the site's trailer."""

    record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number="TRL-1",
        kind="correction",
        occurred_at=at,
        actor="amira",
        moment=moment,
    )


def test_a_correction_moves_the_departure_without_touching_history(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    _stay(database, site, moment)
    corrected = moment + timedelta(hours=31)

    _correct(database, site, corrected, moment=corrected)

    visits = list_visits(database, site["facility"], start=moment, end=moment + timedelta(days=2))
    assert visits[0].departure_at == corrected
    assert visits[0].dwell_minutes(as_of=corrected) == 30 * 60
    events = list_gate_events(
        database, site["facility"], start=moment, end=moment + timedelta(days=2)
    )
    assert [event.kind for event in events] == ["arrival", "departure", "correction"]
    actions = [entry.action for entry in repositories.audit.list_recent(database, 10)]
    assert "gate.correction" in actions


def test_a_correction_with_nothing_to_correct_is_refused(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    with pytest.raises(ConflictError) as refused:
        _correct(database, site, moment, moment=moment)

    assert "no departure to correct" in str(refused.value)


def test_a_correction_stamped_before_the_departure_corrects_nothing(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    """Events are read in time order, so a correction has to come after what it corrects."""
    _stay(database, site, moment)

    with pytest.raises(ConflictError) as refused:
        _correct(database, site, moment - timedelta(hours=1), moment=moment)

    assert "no departure to correct" in str(refused.value)


def test_the_last_correction_wins(
    database: Database, site: dict[str, str], moment: datetime
) -> None:
    _stay(database, site, moment)
    for hours in (31, 33):
        at = moment + timedelta(hours=hours)
        _correct(database, site, at, moment=at)

    visits = list_visits(database, site["facility"], start=moment, end=moment + timedelta(days=3))
    assert visits[0].dwell_minutes(as_of=moment) == 32 * 60
