"""The allocation plans: which money pays which bill, and in what order.

A cheque covering several invoices and a bill covered by several cheques are the same
question asked in two directions. These tests hold both plans and the two services
that walk them, including the site a receipt arrived at.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import billed_invoice, build_site

from bayline.domain.payments import settle_plan, spread_plan, unallocated_cents
from bayline.errors import ConflictError
from bayline.services.billing import outstanding_for
from bayline.services.facilities import create_facility
from bayline.services.integrity import check_money
from bayline.services.invoicing import draft_invoice, issue_and_settle, void_invoice
from bayline.services.payments import allocate_payment, receive_payment
from bayline.services.payments_settle import settle_carrier, settle_invoice
from bayline.store import repositories
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_spread_plan_takes_the_oldest_invoice_first() -> None:
    """The carrier pays the oldest bill first, and each takes what it owes or what is left."""

    assert spread_plan(available_cents=9000, owed=[("a", 5000), ("b", 3000), ("c", 2000)]) == [
        ("a", 5000),
        ("b", 3000),
        ("c", 1000),
    ]
    assert spread_plan(available_cents=1000, owed=[("a", 5000), ("b", 3000)]) == [("a", 1000)]
    assert spread_plan(available_cents=9000, owed=[]) == []
    assert spread_plan(available_cents=0, owed=[("a", 5000)]) == []
    # An invoice that owes nothing is skipped rather than taking a zero allocation.
    assert spread_plan(available_cents=9000, owed=[("a", 0), ("b", 4000)]) == [("b", 4000)]


def test_the_settle_plan_uses_the_oldest_receipt_first() -> None:
    """Money that has waited longest pays the bill first."""

    assert settle_plan(owed_cents=9000, receipts=[("r1", 4000), ("r2", 3000), ("r3", 5000)]) == [
        ("r1", 4000),
        ("r2", 3000),
        ("r3", 2000),
    ]
    assert settle_plan(owed_cents=1000, receipts=[("r1", 4000)]) == [("r1", 1000)]
    assert settle_plan(owed_cents=1000, receipts=[]) == []
    assert settle_plan(owed_cents=0, receipts=[("r1", 4000)]) == []
    assert settle_plan(owed_cents=5000, receipts=[("r1", 0), ("r2", 5000)]) == [("r2", 5000)]


def test_an_invoice_is_settled_from_two_receipts_already_held(database: Database) -> None:
    """Two cheques that arrived before the bill pay it together, and it closes."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    first = receive_payment(database, invoice.id, amount=3000, actor="amira", moment=MOMENT)
    second = receive_payment(
        database,
        invoice.id,
        amount=invoice.total_cents - 3000,
        actor="amira",
        moment=MOMENT + timedelta(hours=1),
    )

    applied = settle_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    assert applied == [(first.id, 3000), (second.id, invoice.total_cents - 3000)]
    settled = repositories.invoices.get(database, invoice.id)
    assert settled.status == "paid"
    assert outstanding_for(database, settled) == 0
    assert [problem.code for problem in check_money(database)] == []


def test_settling_an_invoice_the_carrier_holds_nothing_for_is_refused(database: Database) -> None:
    """An operator asking to settle a bill with no money behind it hears why not."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    with pytest.raises(ConflictError) as refused:
        settle_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    assert "holds no money on account" in refused.value.message
    assert outstanding_for(database, invoice) == invoice.total_cents


def test_the_month_end_sweep_settles_what_the_money_covers(database: Database) -> None:
    """Every invoice the holding can pay is paid, oldest first, and the rest are left alone."""

    site = build_site(database, MOMENT)
    first = billed_invoice(database, site, MOMENT)
    second = billed_invoice(database, site, MOMENT + timedelta(days=40))
    receive_payment(
        database,
        first.id,
        amount=first.total_cents + 500,
        actor="amira",
        moment=MOMENT + timedelta(days=41),
    )

    settled = settle_carrier(
        database, first.carrier_id, actor="amira", moment=MOMENT + timedelta(days=41)
    )

    assert [invoice_id for invoice_id, _plan in settled] == [first.id, second.id]
    assert repositories.invoices.get(database, first.id).status == "paid"
    # The 500 left over goes as far as it goes: the next invoice takes what is left.
    assert settled[1][1] == [(settled[1][1][0][0], 500)]
    assert outstanding_for(database, repositories.invoices.get(database, second.id)) == (
        second.total_cents - 500
    )
    assert [problem.code for problem in check_money(database)] == []


def test_the_sweep_says_nothing_happened_when_no_money_is_held(database: Database) -> None:
    """A carrier that owes money and holds none is not settled and not complained about."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    assert settle_carrier(database, invoice.carrier_id, actor="amira", moment=MOMENT) == []
    assert outstanding_for(database, invoice) == invoice.total_cents


def test_money_received_at_one_site_cannot_pay_another_sites_invoice(database: Database) -> None:
    """Two sites settle their own accounts, so the allocation is refused."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    other = create_facility(
        database,
        code="SOUTH",
        name="South Yard",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=MOMENT,
    )
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_far', ?, NULL, ?, 1000, NULL, "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (other.id, invoice.carrier_id),
        )

    with pytest.raises(ConflictError) as refused:
        allocate_payment(database, "pay_far", invoice.id, amount=1000, actor="amira", moment=MOMENT)

    assert "was billed at site" in refused.value.message
    assert outstanding_for(database, invoice) == invoice.total_cents


def test_issuing_a_bill_pays_it_from_the_money_already_held(database: Database) -> None:
    """A deposit that arrived before the bill existed moves the moment it exists."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    deposit = receive_payment(
        database,
        invoice.id,
        amount=invoice.total_cents + 1000,
        actor="amira",
        moment=MOMENT - timedelta(days=2),
    )
    voided = void_invoice(database, invoice.id, actor="amira", moment=MOMENT)
    assert voided.status == "void"
    drafted = draft_invoice(
        database,
        facility_id=invoice.facility_id,
        carrier_id=invoice.carrier_id,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        actor="amira",
        moment=MOMENT,
    )

    issued, applied = issue_and_settle(database, drafted.id, actor="amira", moment=MOMENT)

    assert issued.status == "paid"
    assert applied == [(deposit.id, drafted.total_cents)]
    assert outstanding_for(database, issued) == 0
    assert (
        unallocated_cents(
            repositories.payments.get(database, deposit.id),
            allocated_cents=drafted.total_cents,
        )
        == 1000
    )


def test_issuing_a_bill_with_nothing_held_issues_it_plainly(database: Database) -> None:
    """No money on account is the ordinary case, not a refusal."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    void_invoice(database, invoice.id, actor="amira", moment=MOMENT)
    drafted = draft_invoice(
        database,
        facility_id=invoice.facility_id,
        carrier_id=invoice.carrier_id,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        actor="amira",
        moment=MOMENT,
    )

    issued, applied = issue_and_settle(database, drafted.id, actor="amira", moment=MOMENT)

    assert issued.status == "issued"
    assert applied == []
    assert outstanding_for(database, issued) == drafted.total_cents
