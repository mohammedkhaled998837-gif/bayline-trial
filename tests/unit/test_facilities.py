"""Facility validation and use cases, including the audit trail they leave."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from tests.support import make_facility

from bayline.domain.facilities import (
    Facility,
    draft_facility,
    rename_facility,
    reschedule_timezone,
)
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.facilities import create_facility, list_facilities, update_facility
from bayline.store import repositories
from bayline.store.db import Database


def _facility(moment: datetime) -> Facility:
    return Facility(
        id="fac_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        code="NORTH",
        name="North Yard",
        timezone="Africa/Cairo",
        created_at=moment,
        updated_at=moment,
    )


def test_draft_facility_normalises_the_code() -> None:
    draft = draft_facility(code=" north-1 ", name=" North Yard ", timezone="Africa/Cairo")

    assert (draft.code, draft.name, draft.timezone) == ("NORTH-1", "North Yard", "Africa/Cairo")


def test_draft_facility_refuses_an_unknown_timezone() -> None:
    with pytest.raises(ValidationError) as raised:
        draft_facility(code="NORTH", name="North Yard", timezone="Cairo")

    assert raised.value.details[0].field == "timezone"


def test_rename_and_timezone_changes_keep_the_identifier(moment: datetime) -> None:
    facility = _facility(moment)

    renamed = rename_facility(facility, "  South Yard ")
    moved = reschedule_timezone(renamed, "Europe/Lisbon")

    assert renamed.id == facility.id
    assert renamed.name == "South Yard"
    assert moved.timezone == "Europe/Lisbon"
    assert moved.code == facility.code


def test_create_facility_stores_it_and_records_the_creation(
    database: Database, moment: datetime
) -> None:
    facility = make_facility(database, moment)

    assert facility.id.startswith("fac_")
    assert repositories.facilities.get(database, facility.id) == facility

    entries = repositories.audit.list_for_entity(database, "facility", facility.id)
    assert [entry.action for entry in entries] == ["facility.create"]
    assert entries[0].actor == "amira"
    assert entries[0].detail == {
        "code": "NORTH",
        "name": "North Yard",
        "timezone": "Africa/Cairo",
    }


def test_create_facility_refuses_a_duplicate_code(database: Database, moment: datetime) -> None:
    create_facility(
        database,
        code="NORTH",
        name="North Yard",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=moment,
    )

    with pytest.raises(ConflictError):
        create_facility(
            database,
            code="north",
            name="Second North",
            timezone_name="Africa/Cairo",
            actor="amira",
            moment=moment,
        )


def test_create_facility_requires_an_actor(database: Database, moment: datetime) -> None:
    with pytest.raises(ValidationError) as raised:
        create_facility(
            database,
            code="NORTH",
            name="North Yard",
            timezone_name="Africa/Cairo",
            actor="   ",
            moment=moment,
        )

    assert raised.value.details[0].field == "actor"
    assert repositories.facilities.list_all(database) == []


def test_update_facility_records_before_and_after(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)

    updated = update_facility(
        database,
        facility.id,
        name="North Dock",
        timezone_name="Europe/Lisbon",
        actor="trial",
        moment=moment,
    )

    assert updated.name == "North Dock"
    assert updated.timezone == "Europe/Lisbon"

    entries = repositories.audit.list_for_entity(database, "facility", facility.id)
    assert [entry.action for entry in entries] == ["facility.create", "facility.update"]
    assert entries[-1].detail == {
        "before": {"name": "North Yard", "timezone": "Africa/Cairo"},
        "after": {"name": "North Dock", "timezone": "Europe/Lisbon"},
    }


def test_update_unknown_facility_fails_loudly(database: Database, moment: datetime) -> None:
    with pytest.raises(NotFoundError):
        update_facility(
            database,
            "fac_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
            name="Ghost",
            actor="amira",
            moment=moment,
        )


def test_list_facilities_is_ordered_by_code(database: Database, moment: datetime) -> None:
    for code in ("ZULU", "ALPHA", "MIKE"):
        create_facility(
            database,
            code=code,
            name=f"{code} yard",
            timezone_name="Africa/Cairo",
            actor="amira",
            moment=moment,
        )

    assert [facility.code for facility in list_facilities(database)] == ["ALPHA", "MIKE", "ZULU"]


def test_updated_at_is_not_taken_from_the_creation_moment(
    database: Database, moment: datetime
) -> None:
    facility = make_facility(database, moment)
    later = datetime(2026, 3, 2, 12, 0, 0, tzinfo=timezone.utc)

    updated = update_facility(
        database, facility.id, name="North Yard 2", actor="amira", moment=later
    )

    assert updated.created_at == moment
    assert updated.updated_at == later
