"""Every site in one table: what is open, what is late, what is still on the yard."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.support import (
    MOMENT,
    billed_invoice,
    build_site,
    make_carrier,
    make_facility,
    sample_facility,
)

from bayline.domain.portfolio import FacilityPosition
from bayline.services.disputes import open_dispute
from bayline.services.payments import record_payment
from bayline.services.portfolio import facility_position, portfolio
from bayline.store.db import Database

LATE = MOMENT + timedelta(days=45)


def test_a_site_with_nothing_open_is_clear(database: Database) -> None:
    site = build_site(database, MOMENT)

    position = facility_position(database, site["facility"], as_of=MOMENT)

    assert position.open_invoices == 0
    assert position.outstanding_cents == 0
    assert position.overdue_cents == 0
    assert position.is_clear


def test_an_unpaid_invoice_is_counted_once(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    position = facility_position(database, site["facility"], as_of=LATE)

    assert position.open_invoices == 1
    assert position.outstanding_cents == 5000
    assert position.overdue_cents == 5000


def test_an_invoice_inside_its_terms_is_not_overdue(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    position = facility_position(database, site["facility"], as_of=MOMENT + timedelta(days=5))

    assert position.outstanding_cents == 5000
    assert position.overdue_cents == 0
    assert position.oldest_days_late == 0


def test_a_receipt_lowers_what_the_row_shows(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="20.00", actor="amira", moment=MOMENT)

    position = facility_position(database, site["facility"], as_of=LATE)

    assert position.outstanding_cents == 3000
    assert position.overdue_cents == 3000


def test_an_open_dispute_is_counted_on_its_own_site(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    other = make_facility(database, MOMENT, code="SOUTH", name="South Yard")
    open_dispute(database, invoice_id=invoice.id, reason="charged twice", actor="amira")

    assert facility_position(database, site["facility"], as_of=LATE).disputes_open == 1
    assert facility_position(database, other.id, as_of=LATE).disputes_open == 0


def test_the_portfolio_lists_every_site_by_code(database: Database) -> None:
    north = build_site(database, MOMENT)
    south = make_facility(database, MOMENT, code="SOUTH", name="South Yard")
    make_carrier(database, MOMENT, code="ZZZ")

    positions = portfolio(database, as_of=LATE)

    assert [position.facility.code for position in positions] == ["NORTH", "SOUTH"]
    assert {position.facility.id for position in positions} == {north["facility"], south.id}


def test_a_site_with_money_owing_is_not_clear() -> None:
    position = FacilityPosition(
        facility=sample_facility(),
        open_invoices=1,
        outstanding_cents=1,
        overdue_cents=0,
        oldest_days_late=0,
        disputes_open=0,
        trailers_on_site=0,
    )

    assert not position.is_clear


def test_the_oldest_late_invoice_sets_the_age(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    position = facility_position(database, site["facility"], as_of=LATE)

    assert position.oldest_days_late == (LATE - (MOMENT + timedelta(days=30))).days
    assert position.facility.timezone == "Africa/Cairo"
    assert isinstance(position.facility.created_at, datetime)
    assert position.facility.created_at.tzinfo == timezone.utc


def test_a_portfolio_about_the_past_does_not_count_a_later_invoice(database: Database) -> None:
    """An invoice raised after the as-of date did not exist for that report.

    The aging report already skipped it; the portfolio counted it, so two money
    reports asked about the same past date answered differently.
    """

    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    position = facility_position(database, site["facility"], as_of=MOMENT - timedelta(days=1))

    assert position.open_invoices == 0
    assert position.outstanding_cents == 0
    assert position.overdue_cents == 0
