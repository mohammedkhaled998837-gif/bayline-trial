"""Detention exposure: pricing the trailers that are still on site."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from tests.support import arrive, build_site, depart

from bayline.domain.reports_exposure import (
    exposure_rows,
)
from bayline.errors import ConflictError
from bayline.services.gate import record_gate_event
from bayline.services.reports_exposure import exposure_report
from bayline.store.db import Database


def test_an_open_trailer_accrues_detention(database: Database, moment: datetime) -> None:
    site = build_site(database, moment)
    arrive(database, site, moment)

    rows = exposure_report(database, site["facility"], as_of=moment + timedelta(hours=26))

    assert len(rows) == 1
    row = rows[0]
    assert row.trailer_number == "TRL-1"
    assert row.dwell_minutes == 26 * 60
    assert row.billable_minutes == 1440
    assert row.accrued_cents == 5000


def test_a_trailer_inside_free_time_accrues_nothing(database: Database, moment: datetime) -> None:
    site = build_site(database, moment)
    arrive(database, site, moment, trailer="TRL-2")

    rows = exposure_report(database, site["facility"], as_of=moment + timedelta(minutes=60))

    assert rows[0].accrued_cents == 0
    assert rows[0].billable_minutes == 0


def test_a_departed_trailer_is_not_exposure(database: Database, moment: datetime) -> None:
    site = build_site(database, moment)
    arrive(database, site, moment, trailer="TRL-3")
    depart(database, site, moment, trailer="TRL-3", offset_hours=30)

    rows = exposure_report(database, site["facility"], as_of=moment + timedelta(hours=40))

    assert rows == []


def test_rows_are_ordered_by_money_at_risk(database: Database, moment: datetime) -> None:
    site = build_site(database, moment)
    arrive(database, site, moment, trailer="TRL-A")
    arrive(database, site, moment, trailer="TRL-B", offset_hours=-48)

    rows = exposure_report(database, site["facility"], as_of=moment + timedelta(hours=26))

    assert [row.trailer_number for row in rows] == ["TRL-B", "TRL-A"]
    assert rows[0].accrued_cents >= rows[1].accrued_cents


def test_a_trailer_without_a_contract_is_priced_at_zero(
    database: Database, moment: datetime
) -> None:
    from tests.support import make_carrier, make_facility

    facility_id = make_facility(database, moment).id
    carrier_id = make_carrier(database, moment, code="ZETA", name="Zeta").id
    record_gate_event(
        database,
        facility_id=facility_id,
        carrier_id=carrier_id,
        trailer_number="TRL-Z",
        kind="arrival",
        occurred_at=moment,
        actor="gate",
        moment=moment,
    )

    rows = exposure_report(database, facility_id, as_of=moment + timedelta(hours=40))

    assert rows[0].accrued_cents == 0


def test_exposure_rows_skip_closed_visits(moment: datetime) -> None:
    from bayline.domain.gate import Visit

    visits = [
        Visit(
            trailer_number="OPEN",
            facility_id="fac_a",
            carrier_id="car_b",
            appointment_id=None,
            arrival_at=moment,
            departure_at=None,
        ),
        Visit(
            trailer_number="CLOSED",
            facility_id="fac_a",
            carrier_id="car_b",
            appointment_id=None,
            arrival_at=moment,
            departure_at=moment + timedelta(hours=2),
        ),
    ]

    rows = exposure_rows(
        visits=visits,
        as_of=moment + timedelta(hours=3),
        price=lambda visit, dwell: (dwell, dwell * 10),
    )

    assert [row.trailer_number for row in rows] == ["OPEN"]
    assert rows[0].accrued_cents == 180 * 10


def test_pricing_an_open_visit_directly_is_refused(database: Database, moment: datetime) -> None:
    from bayline.services.gate import list_visits
    from bayline.services.invoice_planning import visit_charge

    site = build_site(database, moment)
    arrive(database, site, moment)
    visit = list_visits(database, site["facility"], start=moment, end=moment + timedelta(days=1))[0]

    with pytest.raises(ConflictError):
        visit_charge(database, visit)


def test_the_exposure_report_can_be_narrowed_to_one_carrier(
    database: Database, moment: datetime
) -> None:
    """A carrier asking what it is accruing right now should not read the whole site."""

    from bayline.services.carriers import create_carrier

    site = build_site(database, moment)
    arrive(database, site, moment)
    other = create_carrier(database, code="OTHER", name="Other", actor="amira", moment=moment)

    rows = exposure_report(database, site["facility"], as_of=moment + timedelta(hours=26))
    mine = exposure_report(
        database, site["facility"], as_of=moment + timedelta(hours=26), carrier_id=site["carrier"]
    )
    theirs = exposure_report(
        database, site["facility"], as_of=moment + timedelta(hours=26), carrier_id=other.id
    )

    assert [row.trailer_number for row in mine] == [row.trailer_number for row in rows]
    assert theirs == []
