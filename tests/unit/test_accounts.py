"""One rule for "this carrier's account is open", read by every path that uses it.

A booking and a shipment both put work on a site for a carrier, and both used to spell the
refusal themselves. These tests prove the rule now lives once and that every entry point
inherits it, including the CSV import that goes through the same writers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import make_carrier, make_facility

from bayline.errors import ConflictError
from bayline.services.accounts import require_active_carrier
from bayline.services.appointments import create_appointment
from bayline.services.carriers import change_carrier_status
from bayline.services.exchange import import_shipments
from bayline.services.shipments import create_shipment
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _closed_account(database: Database) -> tuple[str, str]:
    facility = make_facility(database, MOMENT)
    carrier = make_carrier(database, MOMENT)
    change_carrier_status(database, carrier.id, status="inactive", actor="amira", moment=MOMENT)
    return facility.id, carrier.id


def test_the_rule_returns_the_carrier_it_checked(database: Database) -> None:
    carrier = make_carrier(database, MOMENT)

    assert require_active_carrier(database, carrier.id) == carrier


def test_a_closed_account_is_refused_with_the_thing_that_was_refused(
    database: Database,
) -> None:
    _facility_id, carrier_id = _closed_account(database)

    with pytest.raises(ConflictError, match="cannot bring a shipment to the dock"):
        require_active_carrier(database, carrier_id, action="bring a shipment to the dock")


def test_both_writers_and_the_import_inherit_the_refusal(database: Database) -> None:
    facility_id, carrier_id = _closed_account(database)

    with pytest.raises(ConflictError, match="inactive"):
        create_appointment(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            kind="drop",
            window_start=MOMENT + timedelta(hours=1),
            window_end=MOMENT + timedelta(hours=2),
            actor="amira",
            moment=MOMENT,
        )
    with pytest.raises(ConflictError, match="inactive"):
        create_shipment(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            reference="PO-1",
            direction="inbound",
            trailer_number="TRL-1",
            actor="amira",
            moment=MOMENT,
        )
    report = import_shipments(
        database,
        "facility_id,carrier_id,reference,direction,trailer_number,seal_number,pieces,weight_lb\n"
        f"{facility_id},{carrier_id},PO-2,inbound,TRL-2,,1,100\n",
        actor="amira",
        moment=MOMENT,
    )
    assert (report.accepted, report.rejected) == (0, 1)
