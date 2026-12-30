"""Recurring bookings: the plan, the week it produces, and what refuses it."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from tests.support import make_carrier, make_door, make_facility

from bayline.domain.templates import TemplateDraft, draft_template, retire, week_dates
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.appointments import create_appointment
from bayline.services.templates import (
    create_template,
    list_templates,
    materialise_week,
    retire_template,
)
from bayline.store import repositories
from bayline.store.db import Database

CAIRO = "Africa/Cairo"
MONDAY = date(2026, 3, 2)
NOW = datetime(2026, 2, 20, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def site(database: Database) -> dict[str, str]:
    facility = make_facility(database, NOW, zone=CAIRO)
    carrier = make_carrier(database, NOW)
    door = make_door(database, facility.id, NOW)
    return {"facility": facility.id, "carrier": carrier.id, "door": door}


def _template(database: Database, site: dict[str, str], **changes: object) -> object:
    arguments: dict[str, object] = {
        "facility_id": site["facility"],
        "carrier_id": site["carrier"],
        "kind": "live",
        "weekday": 1,
        "start_minute": 9 * 60,
        "duration_minutes": 60,
        "door_id": site["door"],
        "actor": "amira",
        "moment": NOW,
    }
    arguments.update(changes)
    return create_template(database, **arguments)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("field", "value"),
    [("weekday", 8), ("start_minute", 24 * 60), ("duration_minutes", 600), ("kind", "unload")],
)
def test_a_draft_refuses_a_value_outside_its_range(field: str, value: object) -> None:
    arguments: dict[str, object] = {
        "facility_id": "fac",
        "carrier_id": "car",
        "door_id": None,
        "kind": "live",
        "weekday": 1,
        "start_minute": 540,
        "duration_minutes": 60,
    }
    arguments[field] = value

    with pytest.raises(ValidationError):
        draft_template(**arguments)  # type: ignore[arg-type]


def test_a_draft_keeps_the_kind_it_was_given() -> None:
    draft = draft_template(
        facility_id="fac",
        carrier_id="car",
        door_id="dor_1",
        kind="drop",
        weekday=3,
        start_minute=0,
        duration_minutes=15,
    )

    assert isinstance(draft, TemplateDraft)
    assert (draft.kind, draft.weekday, draft.door_id) == ("drop", 3, "dor_1")


def test_a_template_is_stored_and_listed(database: Database, site: dict[str, str]) -> None:
    template = _template(database, site)

    listed = list_templates(database, site["facility"])

    assert [row.id for row in listed] == [template.id]  # type: ignore[attr-defined]
    assert listed[0].status == "active"


def test_a_template_for_a_door_elsewhere_is_refused(
    database: Database, site: dict[str, str]
) -> None:
    other = make_facility(database, NOW, code="SOUTH")
    door = make_door(database, other.id, NOW)

    with pytest.raises(ConflictError):
        _template(database, site, door_id=door)


def test_retiring_a_template_is_recorded_once(database: Database, site: dict[str, str]) -> None:
    template = _template(database, site)

    retired = retire_template(database, template.id, actor="amira", moment=NOW)  # type: ignore[attr-defined]

    assert retired.status == "retired"
    with pytest.raises(ValidationError):
        retire_template(database, template.id, actor="amira", moment=NOW)  # type: ignore[attr-defined]


def test_a_missing_template_is_reported(database: Database, site: dict[str, str]) -> None:
    with pytest.raises(NotFoundError):
        retire_template(database, "tpl_missing", actor="amira", moment=NOW)


def test_a_week_produces_one_booking_on_the_matching_day(
    database: Database, site: dict[str, str]
) -> None:
    template = _template(database, site)

    results = materialise_week(
        database, site["facility"], week_start=MONDAY, actor="amira", moment=NOW
    )

    assert len(results) == 1
    assert results[0].template_id == template.id  # type: ignore[attr-defined]
    assert results[0].booked is True
    appointment = repositories.appointments.get(database, results[0].appointment_id or "")
    assert appointment.window_start == datetime(2026, 3, 2, 7, 0, tzinfo=timezone.utc)


def test_a_retired_template_produces_nothing(database: Database, site: dict[str, str]) -> None:
    template = _template(database, site)
    retire_template(database, template.id, actor="amira", moment=NOW)  # type: ignore[attr-defined]

    results = materialise_week(
        database, site["facility"], week_start=MONDAY, actor="amira", moment=NOW
    )

    assert results == []


def test_a_double_booking_is_refused_for_that_day_only(
    database: Database, site: dict[str, str]
) -> None:
    _template(database, site)
    _template(database, site)
    materialise_week(database, site["facility"], week_start=MONDAY, actor="amira", moment=NOW)

    results = materialise_week(
        database, site["facility"], week_start=MONDAY, actor="amira", moment=NOW
    )

    assert len(results) == 2
    assert [result.booked for result in results] == [False, False]
    assert all(result.refused_because for result in results)


def test_a_week_in_the_past_is_refused_with_a_reason(
    database: Database, site: dict[str, str]
) -> None:
    _template(database, site)

    results = materialise_week(
        database,
        site["facility"],
        week_start=MONDAY,
        actor="amira",
        moment=NOW + timedelta(days=30),
    )

    assert [result.booked for result in results] == [False]
    assert "past" in (results[0].refused_because or "")


def test_a_week_has_seven_days_starting_where_asked() -> None:
    days = week_dates(MONDAY)

    assert days[0] == MONDAY
    assert len(days) == 7
    assert days[-1] == MONDAY + timedelta(days=6)


def test_retiring_twice_is_refused_by_the_domain(database: Database, site: dict[str, str]) -> None:
    template = _template(database, site)
    retired = retire(template, moment=NOW)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        retire(retired, moment=NOW)


def test_materialising_needs_a_real_facility(database: Database, site: dict[str, str]) -> None:
    with pytest.raises(NotFoundError):
        materialise_week(database, "fac_missing", week_start=MONDAY, actor="amira", moment=NOW)


def test_a_booking_made_by_hand_still_blocks_the_template(
    database: Database, site: dict[str, str]
) -> None:
    create_appointment(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        kind="live",
        window_start=datetime(2026, 3, 2, 7, 0, tzinfo=timezone.utc),
        window_end=datetime(2026, 3, 2, 8, 0, tzinfo=timezone.utc),
        door_id=site["door"],
        actor="amira",
        moment=NOW,
    )
    _template(database, site)

    results = materialise_week(
        database, site["facility"], week_start=MONDAY, actor="amira", moment=NOW
    )

    assert [result.booked for result in results] == [False]
