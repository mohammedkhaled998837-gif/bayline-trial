"""Money the site is holding: whose it is, and how long it has sat there.

The roll-up is a sum over the receipts `payment unapplied` prints, so these tests check the
sum against the list, and that a receipt no invoice used is the only thing counted.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import billed_invoice, build_site

from bayline.domain.held_money import HeldByCarrier, HeldMonth
from bayline.services.carriers import create_carrier
from bayline.services.payments import (
    receive_on_account,
    record_payment,
)
from bayline.services.payments_receipts import (
    held_by_carrier,
    held_by_month,
    unapplied_receipts,
)
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def issued(database: Database) -> dict[str, object]:
    site = build_site(database, MOMENT)
    return {"site": site, "invoice": billed_invoice(database, site, MOMENT)}


def test_held_money_is_rolled_up_per_carrier(database: Database, issued: dict) -> None:
    site = issued["site"]
    invoice = issued["invoice"]
    other = create_carrier(database, name="Delta Freight", code="DLT", actor="amira")
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="30.00",
        actor="amira",
        moment=MOMENT,
    )
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="20.00",
        actor="amira",
        moment=MOMENT + timedelta(days=4),
    )
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=other.id,
        amount="10.00",
        actor="amira",
        moment=MOMENT,
    )
    record_payment(database, invoice.id, amount="5.00", actor="amira", moment=MOMENT)

    rolled = held_by_carrier(
        database, facility_id=site["facility"], as_of=MOMENT + timedelta(days=6)
    )

    assert [row.name for row in rolled] == ["Acme", "Delta Freight"]
    assert rolled[0].held_cents == 5000
    assert rolled[0].receipt_count == 2
    assert rolled[0].oldest_days == 6
    assert rolled[0].average_cents == 2500
    assert rolled[1].held_cents == 1000
    assert rolled[1].oldest_days == 6


def test_the_roll_up_holds_what_the_unapplied_list_holds(database: Database, issued: dict) -> None:
    site = issued["site"]
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="30.00",
        actor="amira",
        moment=MOMENT,
    )

    listed = unapplied_receipts(database, facility_id=site["facility"])
    rolled = held_by_carrier(database, facility_id=site["facility"], as_of=MOMENT)

    assert sum(left for _, left in listed) == sum(row.held_cents for row in rolled)


def test_a_fully_applied_receipt_is_in_no_roll_up(database: Database, issued: dict) -> None:
    site = issued["site"]
    invoice = issued["invoice"]
    record_payment(
        database,
        invoice.id,
        amount=f"{invoice.total_cents / 100:.2f}",
        actor="amira",
        moment=MOMENT,
    )

    assert held_by_carrier(database, facility_id=site["facility"], as_of=MOMENT) == []


def test_held_money_is_cut_by_the_month_it_arrived(database: Database, issued: dict) -> None:
    site = issued["site"]
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="30.00",
        actor="amira",
        moment=MOMENT,
    )
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="20.00",
        actor="amira",
        moment=MOMENT + timedelta(days=40),
    )

    months = held_by_month(
        database, facility_id=site["facility"], as_of=MOMENT + timedelta(days=45)
    )

    assert [month.month_start.isoformat() for month in months] == ["2026-03-01", "2026-04-01"]
    assert months[0].held_cents == 3000
    assert months[0].receipt_count == 1
    assert months[0].oldest_days == 45
    assert months[1].held_cents == 2000
    assert months[1].oldest_days == 5


def test_the_month_cut_holds_what_the_carrier_cut_holds(database: Database, issued: dict) -> None:
    site = issued["site"]
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="30.00",
        actor="amira",
        moment=MOMENT,
    )

    months = held_by_month(database, facility_id=site["facility"], as_of=MOMENT)
    carriers = held_by_carrier(database, facility_id=site["facility"], as_of=MOMENT)

    assert sum(month.held_cents for month in months) == sum(row.held_cents for row in carriers)


def test_a_month_is_cut_in_the_site_clock(database: Database, issued: dict) -> None:
    site = issued["site"]
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        amount="30.00",
        actor="amira",
        moment=datetime(2026, 3, 31, 23, 40, tzinfo=timezone.utc),
    )

    months = held_by_month(database, facility_id=site["facility"], as_of=MOMENT)

    assert [month.month_start.isoformat() for month in months] == ["2026-04-01"]


def test_an_empty_carrier_row_averages_to_nothing() -> None:
    row = HeldByCarrier(
        carrier_id="car_1",
        name="Acme",
        receipt_count=0,
        held_cents=0,
        oldest_held_on=datetime(2026, 3, 1, tzinfo=timezone.utc).date(),
        oldest_days=0,
    )

    assert row.average_cents == 0


def test_a_month_row_opens_on_its_first_day() -> None:
    row = HeldMonth(
        month_start=datetime(2026, 3, 1, tzinfo=timezone.utc).date(),
        receipt_count=2,
        held_cents=5000,
        oldest_days=9,
    )

    assert row.period_start.isoformat() == "2026-03-01"
