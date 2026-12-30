"""Shipment validation and lifecycle."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from tests.support import make_carrier, make_facility, make_shipment

from bayline.domain.shipments import Shipment, draft_shipment, transition
from bayline.errors import ConflictError, TransitionError, ValidationError
from bayline.services.appointments import create_appointment
from bayline.services.carriers import change_carrier_status
from bayline.services.shipments import advance_shipment, create_shipment, list_shipments
from bayline.store import repositories
from bayline.store.db import Database


@pytest.fixture()
def pair(database: Database, moment: datetime) -> tuple[str, str]:
    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    return facility.id, carrier.id


def test_draft_shipment_upper_cases_reference_and_trailer() -> None:
    draft = draft_shipment(
        facility_id="fac_a",
        carrier_id="car_b",
        reference=" po-1001 ",
        direction="inbound",
        trailer_number=" trl-99 ",
        pieces=12,
        weight_lb=3400,
    )

    assert (draft.reference, draft.trailer_number) == ("PO-1001", "TRL-99")
    assert (draft.pieces, draft.weight_lb) == (12, 3400)


@pytest.mark.parametrize(
    ("field", "value"),
    [("pieces", -1), ("weight_lb", -1), ("pieces", 1.5), ("direction", "sideways")],
)
def test_draft_shipment_refuses_unusable_values(field: str, value: object) -> None:
    arguments: dict[str, object] = {
        "facility_id": "fac_a",
        "carrier_id": "car_b",
        "reference": "PO-1",
        "direction": "inbound",
        "trailer_number": "TRL-1",
    }
    arguments[field] = value

    with pytest.raises(ValidationError):
        draft_shipment(**arguments)  # type: ignore[arg-type]


def test_create_shipment_stores_and_audits_it(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    shipment = create_shipment(
        database,
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference="po-1001",
        direction="inbound",
        trailer_number="trl-99",
        pieces=12,
        weight_lb=3400,
        actor="amira",
        moment=moment,
    )

    assert shipment.status == "planned"
    assert repositories.shipments.get(database, shipment.id) == shipment
    entries = repositories.audit.list_for_entity(database, "shipment", shipment.id)
    assert entries[0].detail["reference"] == "PO-1001"


def test_duplicate_reference_at_one_facility_is_refused(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    make_shipment(database, facility_id, carrier_id, moment)

    with pytest.raises(ConflictError):
        create_shipment(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            reference="po-1",
            direction="outbound",
            trailer_number="TRL-2",
            actor="amira",
            moment=moment,
        )


def test_shipment_moves_along_its_lifecycle(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    shipment = create_shipment(
        database,
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference="PO-1",
        direction="inbound",
        trailer_number="TRL-1",
        actor="amira",
        moment=moment,
    )

    for status in ("in_transit", "at_dock", "closed"):
        shipment = advance_shipment(
            database, shipment.id, status=status, actor="amira", moment=moment
        )

    assert shipment.status == "closed"
    with pytest.raises(TransitionError):
        advance_shipment(database, shipment.id, status="at_dock", actor="amira", moment=moment)


def test_list_shipments_can_be_narrowed_by_status(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    first = create_shipment(
        database,
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference="PO-1",
        direction="inbound",
        trailer_number="TRL-1",
        actor="amira",
        moment=moment,
    )
    create_shipment(
        database,
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference="PO-2",
        direction="outbound",
        trailer_number="TRL-2",
        actor="amira",
        moment=moment,
    )
    advance_shipment(database, first.id, status="in_transit", actor="amira", moment=moment)

    assert [shipment.reference for shipment in list_shipments(database, facility_id)] == [
        "PO-1",
        "PO-2",
    ]
    assert [
        shipment.reference
        for shipment in list_shipments(database, facility_id, status="in_transit")
    ] == ["PO-1"]


def test_transition_helper_refuses_a_final_status(moment: datetime) -> None:
    with pytest.raises(TransitionError):
        transition(_closed_shipment(moment), "in_transit", moment=moment)


def _closed_shipment(moment: datetime) -> Shipment:
    return Shipment(
        id="shp_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        facility_id="fac_a",
        carrier_id="car_b",
        reference="PO-1",
        direction="inbound",
        trailer_number="TRL-1",
        seal_number=None,
        pieces=0,
        weight_lb=0,
        status="closed",
        created_at=moment,
        updated_at=moment,
    )


def test_an_inactive_carrier_is_refused_on_both_the_dock_and_the_booking(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    """The same account rule holds whether the truck is booked in or only its freight is.

    A carrier that has been turned off cannot be booked, and the freight it is bringing
    should not slip in through the shipment register either: both paths say the account is
    inactive, so a desk cannot get a shipment in for an account the yard would refuse.
    """

    facility_id, carrier_id = pair
    change_carrier_status(database, carrier_id, status="inactive", actor="amira", moment=moment)

    with pytest.raises(ConflictError, match="inactive") as shipment_refusal:
        make_shipment(database, facility_id, carrier_id, moment, reference="PO-9")
    with pytest.raises(ConflictError, match="inactive") as booking_refusal:
        create_appointment(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            kind="drop",
            window_start=moment + timedelta(hours=1),
            window_end=moment + timedelta(hours=2),
            actor="amira",
            moment=moment,
        )

    assert "inactive" in str(shipment_refusal.value)
    assert "inactive" in str(booking_refusal.value)
