"""Carrier validation and use cases."""

from __future__ import annotations

from datetime import datetime

import pytest
from tests.support import make_carrier, make_facility, make_shipment

from bayline.domain.carriers import draft_carrier
from bayline.errors import ConflictError, ValidationError
from bayline.services.carriers import (
    change_carrier_status,
    create_carrier,
    list_carriers,
    update_carrier,
)
from bayline.services.shipments import advance_shipment
from bayline.store import repositories
from bayline.store.db import Database


def test_draft_carrier_normalises_scac_and_code() -> None:
    draft = draft_carrier(
        code=" acme ",
        name=" Acme Freight ",
        scac=" acm ",
        contact_email="ops@acme.example",
    )

    assert (draft.code, draft.name, draft.scac, draft.contact_email) == (
        "ACME",
        "Acme Freight",
        "ACM",
        "ops@acme.example",
    )


def test_draft_carrier_treats_a_blank_scac_as_absent() -> None:
    assert draft_carrier(code="ACME", name="Acme", scac="  ").scac is None


@pytest.mark.parametrize("scac", ["A", "ABCDE", "AC1"])
def test_draft_carrier_refuses_an_unusable_scac(scac: str) -> None:
    with pytest.raises(ValidationError):
        draft_carrier(code="ACME", name="Acme", scac=scac)


def test_draft_carrier_refuses_a_malformed_email() -> None:
    with pytest.raises(ValidationError):
        draft_carrier(code="ACME", name="Acme", contact_email="ops@")


def test_create_carrier_stores_and_audits_it(database: Database, moment: datetime) -> None:
    carrier = create_carrier(
        database,
        code="ACME",
        name="Acme Freight",
        scac="ACM",
        contact_email="ops@acme.example",
        actor="amira",
        moment=moment,
    )

    assert carrier.status == "active"
    assert repositories.carriers.get(database, carrier.id) == carrier
    entries = repositories.audit.list_for_entity(database, "carrier", carrier.id)
    assert entries[0].action == "carrier.create"


def test_create_carrier_refuses_a_duplicate_code(database: Database, moment: datetime) -> None:
    create_carrier(database, code="ACME", name="Acme", actor="amira", moment=moment)

    with pytest.raises(ConflictError):
        create_carrier(database, code="acme", name="Acme Two", actor="amira", moment=moment)


def test_update_carrier_replaces_the_contact_address(database: Database, moment: datetime) -> None:
    carrier = create_carrier(
        database,
        code="ACME",
        name="Acme",
        contact_email="billing@acme.example",
        actor="amira",
        moment=moment,
    )

    updated = update_carrier(
        database,
        carrier.id,
        name="Acme Freight",
        contact_email="ap@acme.example",
        actor="amira",
        moment=moment,
    )

    assert updated.name == "Acme Freight"
    assert updated.contact_email == "ap@acme.example"
    entries = repositories.audit.list_for_entity(database, "carrier", carrier.id)
    assert entries[-1].detail == {
        "before": {"name": "Acme", "contact_email": "billing@acme.example"},
        "after": {"name": "Acme Freight", "contact_email": "ap@acme.example"},
    }


def test_update_carrier_can_clear_the_contact_address(database: Database, moment: datetime) -> None:
    carrier = create_carrier(
        database,
        code="ACME",
        name="Acme",
        contact_email="billing@acme.example",
        actor="amira",
        moment=moment,
    )

    updated = update_carrier(database, carrier.id, name="Acme", actor="amira", moment=moment)

    assert updated.contact_email is None


def test_status_changes_are_recorded(database: Database, moment: datetime) -> None:
    carrier = make_carrier(database, moment)

    closed = change_carrier_status(
        database, carrier.id, status="inactive", actor="amira", moment=moment
    )
    reopened = change_carrier_status(
        database, carrier.id, status="active", actor="amira", moment=moment
    )

    assert closed.status == "inactive"
    assert reopened.status == "active"
    with pytest.raises(ValidationError):
        change_carrier_status(database, carrier.id, status="paused", actor="amira", moment=moment)


def test_list_carriers_is_ordered_by_code(database: Database, moment: datetime) -> None:
    for code in ("ZETA", "ACME"):
        create_carrier(database, code=code, name=code.title(), actor="amira", moment=moment)

    assert [carrier.code for carrier in list_carriers(database)] == ["ACME", "ZETA"]


def test_a_carrier_with_freight_still_coming_cannot_be_turned_off(
    database: Database, moment: datetime
) -> None:
    """The deactivation guard reads the same expectation the shipment register enforces.

    The register refuses a new shipment for a closed account, so a shipment left open would
    be the one way a closed carrier still turns up at the dock. The account is refused with
    the reference named, and turning the shipment off lets the account close.
    """

    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    shipment_id = make_shipment(database, facility.id, carrier.id, moment, reference="PO-77")

    with pytest.raises(ConflictError, match="PO-77"):
        change_carrier_status(database, carrier.id, status="inactive", actor="amira", moment=moment)

    advance_shipment(database, shipment_id, status="cancelled", actor="amira", moment=moment)
    closed = change_carrier_status(
        database, carrier.id, status="inactive", actor="amira", moment=moment
    )

    assert closed.status == "inactive"
