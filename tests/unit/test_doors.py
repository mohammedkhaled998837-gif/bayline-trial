"""Door validation, registration and status changes."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from tests.support import make_door

from bayline.domain.doors import Door, draft_door, return_to_service, take_out_of_service
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.doors import change_door_status, create_door, list_doors
from bayline.services.facilities import create_facility
from bayline.store import repositories
from bayline.store.db import Database


@pytest.fixture()
def facility_id(database: Database, moment: datetime) -> str:
    return create_facility(
        database,
        code="NORTH",
        name="North Yard",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=moment,
    ).id


def test_draft_door_normalises_and_accepts_a_yard_position() -> None:
    draft = draft_door(
        facility_id="fac_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        code=" yard-2 ",
        kind="yard",
        trailer_limit_ft=53,
    )

    assert (draft.code, draft.kind, draft.trailer_limit_ft, draft.hazmat_allowed) == (
        "YARD-2",
        "yard",
        53,
        False,
    )


@pytest.mark.parametrize("trailer_limit_ft", [19, 61, 53.0, "53", True])
def test_draft_door_refuses_an_unusable_trailer_limit(trailer_limit_ft: object) -> None:
    with pytest.raises(ValidationError):
        draft_door(
            facility_id="fac_1",
            code="DOCK-1",
            kind="dock",
            trailer_limit_ft=trailer_limit_ft,
        )


def test_draft_door_refuses_an_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        draft_door(facility_id="fac_1", code="DOCK-1", kind="ramp", trailer_limit_ft=53)


def test_create_door_records_it_against_the_facility(
    database: Database, facility_id: str, moment: datetime
) -> None:
    door = create_door(
        database,
        facility_id=facility_id,
        code="DOCK-1",
        kind="dock",
        trailer_limit_ft=53,
        hazmat_allowed=True,
        actor="amira",
        moment=moment,
    )
    door_id = door.id

    stored = repositories.doors.get(database, door_id)
    assert stored.facility_id == facility_id
    assert stored.code == "DOCK-1"
    assert stored.status == "active"
    entries = repositories.audit.list_for_entity(database, "door", door_id)
    assert entries[0].detail == {
        "facility_id": facility_id,
        "code": "DOCK-1",
        "kind": "dock",
        "trailer_limit_ft": 53,
        "hazmat_allowed": True,
    }


def test_create_door_refuses_a_code_already_painted_on_another_door(
    database: Database, facility_id: str, moment: datetime
) -> None:
    create_door(
        database,
        facility_id=facility_id,
        code="DOCK-1",
        kind="dock",
        trailer_limit_ft=53,
        actor="amira",
        moment=moment,
    )

    with pytest.raises(ConflictError):
        create_door(
            database,
            facility_id=facility_id,
            code="dock-1",
            kind="dock",
            trailer_limit_ft=53,
            actor="amira",
            moment=moment,
        )


def test_create_door_requires_a_real_facility(database: Database, moment: datetime) -> None:
    with pytest.raises(NotFoundError):
        create_door(
            database,
            facility_id="fac_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
            code="DOCK-1",
            kind="dock",
            trailer_limit_ft=53,
            actor="amira",
            moment=moment,
        )


def test_status_changes_are_recorded_and_idempotent(
    database: Database, facility_id: str, moment: datetime
) -> None:
    door_id = make_door(database, facility_id, moment)

    closed = change_door_status(
        database, door_id, status="out_of_service", actor="amira", moment=moment
    )
    again = change_door_status(
        database, door_id, status="out_of_service", actor="amira", moment=moment
    )
    reopened = change_door_status(database, door_id, status="active", actor="amira", moment=moment)

    assert closed.status == "out_of_service"
    assert again.status == "out_of_service"
    assert reopened.status == "active"
    actions = [
        entry.action for entry in repositories.audit.list_for_entity(database, "door", door_id)
    ]
    assert actions == ["door.create", "door.status", "door.status"]


def test_status_change_refuses_an_unknown_status(
    database: Database, facility_id: str, moment: datetime
) -> None:
    door_id = make_door(database, facility_id, moment)

    with pytest.raises(ValidationError):
        change_door_status(database, door_id, status="closed", actor="amira", moment=moment)


def test_list_doors_is_scoped_to_one_facility(
    database: Database, facility_id: str, moment: datetime
) -> None:
    other = create_facility(
        database,
        code="SOUTH",
        name="South Yard",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=moment,
    )
    for code in ("DOCK-2", "DOCK-1"):
        create_door(
            database,
            facility_id=facility_id,
            code=code,
            kind="dock",
            trailer_limit_ft=53,
            actor="amira",
            moment=moment,
        )
    create_door(
        database,
        facility_id=other.id,
        code="DOCK-9",
        kind="dock",
        trailer_limit_ft=53,
        actor="amira",
        moment=moment,
    )

    assert [door.code for door in list_doors(database, facility_id)] == ["DOCK-1", "DOCK-2"]


def test_domain_status_helpers_keep_the_identity() -> None:
    door = Door(
        id="dor_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        facility_id="fac_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        code="DOCK-1",
        kind="dock",
        trailer_limit_ft=53,
        hazmat_allowed=False,
        status="active",
        created_at=datetime(2026, 3, 2, 9, 30, tzinfo=timezone.utc),
        updated_at=datetime(2026, 3, 2, 9, 30, tzinfo=timezone.utc),
    )

    assert take_out_of_service(door).status == "out_of_service"
    assert return_to_service(door).status == "active"
    assert take_out_of_service(door).id == door.id
