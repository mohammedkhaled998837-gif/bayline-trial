"""Refunds: money going back out, and the ceiling it is held to."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import billed_invoice, build_site, refund_for

from bayline.cli.commands.invoice_views import balance
from bayline.domain.invoicing import Invoice
from bayline.domain.refunds import (
    balance_after_refund,
    draft_refund,
    refundable_cents,
    sent_back_on,
)
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.billing import outstanding_cents
from bayline.services.integrity import check_money
from bayline.services.integrity_codes import REFUND_OVER_RECEIVED
from bayline.services.invoice_history import history_for_invoice
from bayline.services.payments import record_payment
from bayline.services.refunds import create_refund, refunds_for_invoice
from bayline.services.reports import (
    cash_report,
)
from bayline.store import repositories
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _invoice(status: str = "issued", total_cents: int = 5_000) -> Invoice:
    return Invoice(
        id="inv_1",
        facility_id="fac_1",
        carrier_id="car_1",
        number="NORTH-2026-00001",
        period_start=MOMENT,
        period_end=MOMENT + timedelta(days=30),
        status=status,
        issued_at=MOMENT,
        due_at=MOMENT + timedelta(days=30),
        subtotal_cents=total_cents,
        tax_cents=0,
        total_cents=total_cents,
        created_at=MOMENT,
        updated_at=MOMENT,
        lines=(),
    )


def test_only_money_that_arrived_can_go_back() -> None:
    assert refundable_cents(paid_cents=5_000, refunded_cents=0) == 5_000
    assert refundable_cents(paid_cents=5_000, refunded_cents=2_000) == 3_000
    assert refundable_cents(paid_cents=5_000, refunded_cents=5_000) == 0


def test_a_refund_cannot_exceed_what_is_left_to_refund() -> None:
    with pytest.raises(ConflictError) as refused:
        draft_refund(
            amount="30.00",
            reason="goodwill",
            invoice=_invoice(),
            credited_cents=0,
            paid_cents=2_000,
            refunded_cents=0,
        )

    assert "2000 cents left to refund" in str(refused.value)


def test_a_refund_of_nothing_is_refused() -> None:
    with pytest.raises(ValidationError):
        draft_refund(
            amount="0.00",
            reason="goodwill",
            invoice=_invoice(),
            credited_cents=0,
            paid_cents=2_000,
            refunded_cents=0,
        )


def test_a_refund_needs_a_reason() -> None:
    with pytest.raises(ValidationError):
        draft_refund(
            amount="1.00",
            reason="  ",
            invoice=_invoice(),
            credited_cents=0,
            paid_cents=2_000,
            refunded_cents=0,
        )


def test_a_draft_invoice_cannot_be_refunded() -> None:
    with pytest.raises(ConflictError):
        draft_refund(
            amount="1.00",
            reason="goodwill",
            invoice=_invoice(status="draft"),
            credited_cents=0,
            paid_cents=0,
            refunded_cents=0,
        )


def test_the_balance_comes_back_when_money_goes_back() -> None:
    invoice = _invoice()

    assert balance_after_refund(invoice, credited_cents=0, paid_cents=5_000, refunded_cents=0) == 0
    assert (
        balance_after_refund(invoice, credited_cents=0, paid_cents=5_000, refunded_cents=1_000)
        == 1_000
    )


def test_a_refund_is_stored_and_counted(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    with database.transaction():
        stored = repositories.refunds.insert(
            database,
            facility_id=invoice.facility_id,
            invoice_id=invoice.id,
            carrier_id=invoice.carrier_id,
            amount_cents=500,
            reason="goodwill",
            refunded_at=MOMENT,
            moment=MOMENT,
        )

    assert repositories.refunds.get(database, stored.id) == stored
    assert repositories.refunds.refunded_total_cents(database, invoice.id) == 500
    assert repositories.refunds.list_for_invoice(database, invoice.id) == [stored]
    assert repositories.refunds.list_for_facility(database, invoice.facility_id) == [stored]
    with pytest.raises(NotFoundError):
        repositories.refunds.get(database, "ref_missing")


def test_a_refund_is_recorded_with_an_audit_line(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    refund = create_refund(
        database, invoice.id, amount="10.00", reason="overcharged", actor="amira", moment=MOMENT
    )

    assert refund.amount_cents == 1000
    assert repositories.refunds.refunded_total_cents(database, invoice.id) == 1000
    entry = repositories.audit.list_recent(database, limit=1)[0]
    assert entry.action == "refund.create"
    assert entry.detail["amount_cents"] == 1000
    assert entry.detail["paid_before_cents"] == 5000


def test_two_refunds_cannot_send_back_more_than_arrived(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    refund_for(database, invoice.id, "40.00")

    with pytest.raises(ConflictError) as refused:
        create_refund(
            database,
            invoice.id,
            amount="20.00",
            reason="again",
            actor="amira",
            moment=MOMENT,
        )

    assert "1000 cents left to refund" in str(refused.value)
    assert repositories.refunds.refunded_total_cents(database, invoice.id) == 4000


def test_the_refunds_of_one_invoice_are_listed_oldest_first(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    first = create_refund(
        database, invoice.id, amount="5.00", reason="one", actor="amira", moment=MOMENT
    )
    second = create_refund(
        database,
        invoice.id,
        amount="5.00",
        reason="two",
        actor="amira",
        moment=MOMENT + timedelta(days=1),
    )

    assert refunds_for_invoice(database, invoice.id) == [first, second]


def test_a_refund_puts_the_money_back_on_the_balance(database: Database) -> None:
    """Money that went back is money that did not stay, so the invoice owes it again."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    assert outstanding_cents(database, invoice.id) == 0

    refund_for(database, invoice.id)

    assert outstanding_cents(database, invoice.id) == 1000
    figures = balance(database=database, invoice=repositories.invoices.get(database, invoice.id))
    assert figures.refunded_cents == 1000
    assert figures.paid_cents == 5000
    assert figures.outstanding_cents == 1000


def test_the_cash_report_shows_money_going_back_out(database: Database) -> None:
    """Cash in and cash out are one report, and the kind is what tells them apart."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    refund_for(database, invoice.id, moment=MOMENT + timedelta(days=1))

    rows = cash_report(
        database,
        invoice.facility_id,
        start=MOMENT - timedelta(days=1),
        end=MOMENT + timedelta(days=2),
    )

    assert [row.kind for row in rows] == ["receipt", "refund"]
    assert rows[1].amount_cents == 1000
    assert rows[1].applied_cents == 0
    assert rows[1].reference == "overcharged"


def test_a_refund_bigger_than_the_receipts_is_named_by_the_check(database: Database) -> None:
    """The command refuses it, so the check is what catches a row that predates the rule."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction():
        repositories.refunds.insert(
            database,
            facility_id=invoice.facility_id,
            invoice_id=invoice.id,
            carrier_id=invoice.carrier_id,
            amount_cents=1000,
            reason="planted",
            refunded_at=MOMENT,
            moment=MOMENT,
        )

    codes = [problem.code for problem in check_money(database)]

    assert REFUND_OVER_RECEIVED in codes


def test_a_refund_on_a_paid_invoice_reopens_it_and_keeps_its_date(database: Database) -> None:
    """Every report that counts issued invoices has to see the money owed again.

    The status was the thing the aging report and the portfolio filtered on, so a
    refund that left money owing had to move the invoice back to issued - and keep
    the day it went out, because that is what it ages from.
    """

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    paid = repositories.invoices.get(database, invoice.id)
    assert paid.status == "paid"

    create_refund(
        database,
        invoice.id,
        amount="10.00",
        reason="overcharged",
        actor="amira",
        moment=MOMENT + timedelta(days=5),
    )

    reopened = repositories.invoices.get(database, invoice.id)
    assert reopened.status == "issued"
    assert reopened.issued_at == paid.issued_at
    assert reopened.due_at == paid.due_at
    assert reopened.paid_at is None
    assert outstanding_cents(database, invoice.id) == 1000


def test_the_history_of_one_invoice_ends_at_what_it_owes(database: Database) -> None:
    """Credited, received and refunded, each with the balance after it."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    refund_for(database, invoice.id, moment=MOMENT + timedelta(days=1))

    entries = history_for_invoice(database, invoice.id)

    assert [entry.kind for entry in entries] == ["issued", "receipt", "refund"]
    assert entries[-1].balance_cents == 1000
    assert entries[-1].balance_cents == outstanding_cents(database, invoice.id)


def test_a_refund_can_be_dated_to_the_day_the_money_left() -> None:
    """The rule keeps the day it is given and refuses a day that has not happened."""

    moment = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)

    assert sent_back_on(moment, None) == moment
    assert sent_back_on(moment, datetime(2026, 2, 27, 9, 0, tzinfo=timezone.utc)) == datetime(
        2026, 2, 27, 9, 0, tzinfo=timezone.utc
    )
    with pytest.raises(ConflictError) as refused:
        sent_back_on(moment, datetime(2026, 3, 3, 9, 0, tzinfo=timezone.utc))
    assert "has not happened yet" in refused.value.message
