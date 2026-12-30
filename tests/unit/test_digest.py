"""The weekly page: the totals it prints and the movement it counts."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from tests.support import MOMENT, billed_invoice, build_site, refund_for

from bayline.domain.digest import CarrierOverdue, Digest, WeekMovement
from bayline.domain.documents_layout import WIDTH
from bayline.domain.notice_pages import render_digest
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.digest import weekly_digest
from bayline.services.disputes import open_dispute
from bayline.services.invoicing import void_invoice
from bayline.services.payments import allocate_payment, receive_payment, record_payment
from bayline.services.promises import promise_invoice
from bayline.store.db import Database

LATER = MOMENT + timedelta(days=40)


def _empty_digest(**changes: object) -> Digest:
    base: dict[str, object] = {
        "sites": (),
        "late_carriers": (),
        "movement": WeekMovement(
            invoices_issued=0,
            billed_cents=0,
            credited_cents=0,
            collected_cents=0,
            refunded_cents=0,
        ),
        "disputes_open": 0,
        "oldest_dispute_days": 0,
    }
    base.update(changes)
    return Digest(**base)  # type: ignore[arg-type]


def test_a_site_with_nothing_open_still_makes_a_page(database: Database) -> None:
    build_site(database, MOMENT)

    digest = weekly_digest(database, as_of=MOMENT)

    assert len(digest.sites) == 1
    assert digest.outstanding_cents == 0
    assert digest.late_carriers == ()


def test_the_page_adds_the_sites_up(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    digest = weekly_digest(database, as_of=LATER)

    assert digest.outstanding_cents == 5000
    assert digest.overdue_cents == 5000


def test_a_late_carrier_is_named_once_with_its_total(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    digest = weekly_digest(database, as_of=LATER)

    assert [carrier.code for carrier in digest.late_carriers] == ["ACME"]
    assert digest.late_carriers[0].invoices == 1
    assert digest.late_carriers[0].overdue_cents == 5000
    assert digest.late_carriers[0].oldest_days_late == (LATER - (MOMENT + timedelta(days=30))).days


def test_the_movement_counts_what_the_week_billed(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    digest = weekly_digest(database, as_of=MOMENT + timedelta(days=3))

    assert digest.movement.invoices_issued == 1
    assert digest.movement.billed_cents == invoice.total_cents


def test_an_older_invoice_is_outside_the_window(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    digest = weekly_digest(database, as_of=MOMENT + timedelta(days=30), days=7)

    assert digest.movement.invoices_issued == 0


def test_credits_and_receipts_lower_the_net(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    issue_credit_note(
        database, invoice.id, amount="10.00", reason="late door", actor="amira", moment=MOMENT
    )
    record_payment(database, invoice.id, amount="20.00", actor="amira", moment=MOMENT)

    movement = weekly_digest(database, as_of=MOMENT + timedelta(days=1)).movement

    assert movement.credited_cents == 1000
    assert movement.collected_cents == 2000
    assert movement.net_cents == movement.billed_cents - 3000


def test_an_open_dispute_and_its_age_reach_the_page(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    open_dispute(
        database, invoice_id=invoice.id, reason="charged twice", actor="amira", moment=MOMENT
    )

    digest = weekly_digest(database, as_of=MOMENT + timedelta(days=4))

    assert digest.disputes_open == 1
    assert digest.oldest_dispute_days == 4


def test_the_page_prints_the_totals_it_was_given() -> None:
    movement = WeekMovement(
        invoices_issued=2,
        billed_cents=10000,
        credited_cents=1000,
        collected_cents=4000,
        refunded_cents=500,
    )
    digest = _empty_digest(
        late_carriers=(
            CarrierOverdue(
                code="ACME", name="Acme", invoices=2, overdue_cents=5000, oldest_days_late=12
            ),
        ),
        movement=movement,
    )

    page = render_digest(digest, as_of=LATER, zone="Africa/Cairo")

    assert "WEEKLY DIGEST" in page
    assert "Late carrier" in page
    assert "ACME Acme (2 inv, 12d)" in page
    assert "$50.00" in page
    assert "Net this week" in page
    assert "$50.00" in page


def test_the_page_fits_its_width_and_has_no_trailing_space() -> None:
    digest = _empty_digest(
        late_carriers=(
            CarrierOverdue(
                code="ACME",
                name="Acme Haulage and Storage Company of the Eastern Delta",
                invoices=9,
                overdue_cents=999999,
                oldest_days_late=365,
            ),
        )
    )

    page = render_digest(digest, as_of=LATER, zone="Africa/Cairo")

    assert all(len(line) <= WIDTH for line in page.splitlines())
    assert all(line == line.rstrip() for line in page.splitlines())


def test_the_page_keeps_the_order_of_the_digest() -> None:
    digest = _empty_digest(
        late_carriers=(
            CarrierOverdue(code="AAA", name="A", invoices=1, overdue_cents=900, oldest_days_late=3),
            CarrierOverdue(code="BBB", name="B", invoices=1, overdue_cents=100, oldest_days_late=1),
        )
    )

    page = render_digest(digest, as_of=datetime(2026, 5, 1, tzinfo=timezone.utc), zone="UTC")

    assert page.index("AAA") < page.index("BBB")


def test_a_voided_invoice_is_not_billed_in_the_week(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    issue_credit_note(
        database, invoice.id, amount="5.00", reason="goodwill", actor="amira", moment=MOMENT
    )
    void_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    digest = weekly_digest(database, as_of=MOMENT)

    assert digest.movement.invoices_issued == 0
    assert digest.movement.billed_cents == 0
    assert digest.movement.credited_cents == 0


def test_a_week_that_sent_money_back_says_so(database: Database) -> None:
    """Collected and refunded are two lines, and the net adds the money that went out."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    refund_for(database, invoice.id, moment=MOMENT + timedelta(days=1))

    digest = weekly_digest(database, as_of=MOMENT + timedelta(days=2))

    assert digest.movement.collected_cents == 5000
    assert digest.movement.refunded_cents == 1000
    assert digest.movement.net_cents == 5000 - 5000 + 1000


def test_the_digest_reports_the_money_held_on_account(database: Database) -> None:
    """A week that collected more than it billed says where the difference sits."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount=invoice.total_cents + 2500, actor="amira", moment=MOMENT
    )
    allocate_payment(
        database,
        receipt.id,
        invoice.id,
        amount=invoice.total_cents,
        actor="amira",
        moment=MOMENT,
    )

    digest = weekly_digest(database, as_of=MOMENT + timedelta(days=1))

    assert digest.held_cents == 2500
    page = render_digest(digest, as_of=MOMENT + timedelta(days=1), zone="Africa/Cairo")
    assert "Held on account" in page
    assert "$25.00" in page


def test_a_digest_with_nothing_held_prints_no_holding_line(database: Database) -> None:
    """A site that holds nothing for anyone does not carry an empty row."""

    digest = weekly_digest(database, as_of=MOMENT)

    assert digest.held_cents == 0
    page = render_digest(digest, as_of=MOMENT, zone="Africa/Cairo")
    assert "Held on account" not in page


def test_a_promised_bill_still_counts_as_overdue_on_the_week(database: Database) -> None:
    """The letter may wait for a promise; the week's overdue figure is the aging truth."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    promise_invoice(
        database,
        invoice.id,
        amount="50.00",
        promised_for=date(2026, 4, 20),
        actor="amira",
        moment=MOMENT,
    )

    digest = weekly_digest(database, as_of=LATER)

    assert digest.late_carriers[0].overdue_cents == 5000


def test_the_page_names_what_the_carriers_promised_for_the_week(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    promise_invoice(
        database,
        invoice.id,
        amount="20.00",
        promised_for=(LATER + timedelta(days=2)).date(),
        actor="amira",
        moment=MOMENT,
    )

    digest = weekly_digest(database, as_of=LATER)

    assert digest.promised_cents == 2000
    assert "Promised this week" in render_digest(digest, as_of=LATER, zone="UTC")


def test_a_promise_beyond_the_week_is_not_in_the_week_s_figure(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    promise_invoice(
        database,
        invoice.id,
        amount="20.00",
        promised_for=(LATER + timedelta(days=20)).date(),
        actor="amira",
        moment=MOMENT,
    )

    digest = weekly_digest(database, as_of=LATER)

    assert digest.promised_cents == 0


def test_the_page_says_how_many_calls_the_morning_holds(database: Database) -> None:
    """One late bill is one call; the page and the worklist count the same thing."""

    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    digest = weekly_digest(database, as_of=LATER)

    assert digest.calls_today == 1
    assert "Calls today" in render_digest(digest, as_of=LATER, zone="UTC")


def test_a_site_with_nothing_late_has_no_calls(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    digest = weekly_digest(database, as_of=LATER)

    assert digest.calls_today == 0
