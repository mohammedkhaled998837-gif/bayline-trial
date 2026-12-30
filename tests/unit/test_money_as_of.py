"""Every money surface asked about a past date has to answer with the same number.

The aging report, the portfolio, the reminder letter and the statement are four
ways of asking "what did this carrier owe at that moment". They are written in
four places, and each one has to pass that moment down to the rule that counts
credits and receipts, or one of them quietly answers with today's figure.
"""

from __future__ import annotations

from datetime import timedelta

from tests.support import MOMENT, billed_invoice, build_site

from bayline.services.billing import outstanding_cents
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.payments import record_payment
from bayline.services.portfolio import facility_position
from bayline.services.reminders import overdue_reminders
from bayline.services.reports_carriers import (
    aging_report,
)
from bayline.services.statements import carrier_statement
from bayline.store.db import Database

PAST = MOMENT + timedelta(days=45)


def _site_with_late_money(database: Database) -> dict[str, object]:
    """One issued invoice, with a receipt and a credit note raised after the date."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(
        database, invoice.id, amount="20.00", actor="amira", moment=PAST + timedelta(days=1)
    )
    issue_credit_note(
        database,
        invoice.id,
        amount="5.00",
        reason="goodwill",
        actor="amira",
        moment=PAST + timedelta(days=2),
    )
    return {"site": site, "invoice": invoice}


def test_four_surfaces_asked_about_a_past_date_agree(database: Database) -> None:
    seeded = _site_with_late_money(database)
    site, invoice = seeded["site"], seeded["invoice"]

    buckets = aging_report(database, site["facility"], as_of=PAST)
    position = facility_position(database, site["facility"], as_of=PAST)
    reminders = overdue_reminders(database, site["facility"], as_of=PAST)
    statement = carrier_statement(
        database, site["carrier"], start=MOMENT - timedelta(days=1), end=PAST
    )

    assert sum(bucket.total_cents for bucket in buckets) == invoice.total_cents
    assert position.outstanding_cents == invoice.total_cents
    assert position.overdue_cents == invoice.total_cents
    assert reminders[0].total_cents == invoice.total_cents
    assert statement.closing_balance_cents == invoice.total_cents


def test_the_same_four_surfaces_agree_after_the_money_arrived(database: Database) -> None:
    """The date is the only thing that changes; the four answers still meet."""

    seeded = _site_with_late_money(database)
    site, invoice = seeded["site"], seeded["invoice"]
    later = PAST + timedelta(days=3)

    owed = invoice.total_cents - 2000 - 500
    buckets = aging_report(database, site["facility"], as_of=later)
    position = facility_position(database, site["facility"], as_of=later)
    reminders = overdue_reminders(database, site["facility"], as_of=later)
    statement = carrier_statement(
        database, site["carrier"], start=MOMENT - timedelta(days=1), end=later
    )

    assert sum(bucket.total_cents for bucket in buckets) == owed
    assert position.outstanding_cents == owed
    assert reminders[0].total_cents == owed
    assert statement.closing_balance_cents == owed
    assert outstanding_cents(database, invoice.id) == owed


def test_a_past_date_before_the_invoice_was_raised_owes_nothing(database: Database) -> None:
    seeded = _site_with_late_money(database)
    site = seeded["site"]
    before = MOMENT - timedelta(days=1)

    assert (
        sum(bucket.total_cents for bucket in aging_report(database, site["facility"], as_of=before))
        == 0
    )
    assert facility_position(database, site["facility"], as_of=before).outstanding_cents == 0
    assert overdue_reminders(database, site["facility"], as_of=before) == []


def test_a_paid_invoice_is_left_out_of_the_aging_report(database: Database) -> None:
    """The domain decides which invoices the report counts, and it is asked once."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    assert (
        sum(bucket.total_cents for bucket in aging_report(database, site["facility"], as_of=PAST))
        == 0
    )
