"""The overdue letter: what it says, and which carriers get one."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from tests.support import (
    MOMENT,
    billed_invoice,
    book_live_visit,
    build_site,
    sample_carrier,
    sample_facility,
)

from bayline.domain.documents_layout import WIDTH
from bayline.domain.invoicing import Invoice
from bayline.domain.notice_pages import render_reminder
from bayline.domain.reminders import Reminder, ReminderLine
from bayline.services.invoicing import draft_invoice, issue_invoice
from bayline.services.payments import record_payment
from bayline.services.promises import promise_invoice
from bayline.services.reminders import overdue_reminders
from bayline.store.db import Database

LATE = datetime(2026, 4, 10, 9, 0, tzinfo=timezone.utc)


def _reminder(*days_late: int) -> Reminder:
    lines = tuple(
        ReminderLine(
            number=f"NORTH-2026-{index:05d}",
            due_at=LATE - timedelta(days=late),
            days_late=late,
            outstanding_cents=1000 * (index + 1),
        )
        for index, late in enumerate(days_late, start=1)
    )
    return Reminder(carrier=sample_carrier(), lines=lines)


def test_the_letter_names_the_carrier_and_the_facility() -> None:
    page = render_reminder(_reminder(10), facility=sample_facility(), as_of=LATE)

    assert "Acme Haulage (ACME)" in page
    assert "North Yard (NORTH)" in page
    assert "billing@acme.example" in page


def test_every_late_invoice_appears_with_its_age() -> None:
    page = render_reminder(_reminder(10, 3), facility=sample_facility(), as_of=LATE)

    assert "NORTH-2026-00001" in page
    assert "(10d)" in page
    assert "NORTH-2026-00002" in page
    assert "(3d)" in page


def test_the_letter_totals_what_is_owed() -> None:
    page = render_reminder(_reminder(10, 3), facility=sample_facility(), as_of=LATE)

    assert "Total overdue" in page
    assert "$30.00" in page


def test_the_letter_fits_the_page_width() -> None:
    page = render_reminder(_reminder(400), facility=sample_facility(), as_of=LATE)

    assert all(len(line) <= WIDTH for line in page.splitlines())
    assert all(line == line.rstrip() for line in page.splitlines())


def test_an_invoice_still_inside_its_terms_is_left_out(database: Database) -> None:
    site = build_site(database, MOMENT)
    book_live_visit(database, site, MOMENT, hours=26)
    invoice = draft_invoice(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        period_start=MOMENT,
        period_end=MOMENT + timedelta(days=30),
        actor="amira",
    )
    issue_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    assert overdue_reminders(database, site["facility"], as_of=MOMENT) == []


def test_a_settled_invoice_is_left_out(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(
        database, invoice.id, amount="50.00", reference="TRX-1", actor="amira", moment=MOMENT
    )

    assert overdue_reminders(database, site["facility"], as_of=LATE) == []


def test_the_service_gathers_one_letter_per_carrier(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    reminders = overdue_reminders(database, site["facility"], as_of=LATE)

    assert [reminder.carrier.code for reminder in reminders] == ["ACME"]
    assert reminders[0].lines[0].days_late == (LATE - (MOMENT + timedelta(days=30))).days
    assert reminders[0].total_cents == 5000


def test_a_letter_about_a_past_date_ignores_money_that_arrived_later(
    database: Database,
) -> None:
    """The aging report answers as of a date, so the letter for that date has to as well."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(
        database,
        invoice.id,
        amount="20.00",
        actor="amira",
        moment=LATE + timedelta(days=1),
    )

    reminders = overdue_reminders(database, site["facility"], as_of=LATE)

    assert reminders[0].total_cents == invoice.total_cents


def test_a_promise_for_a_day_ahead_keeps_its_invoice_out_of_the_list(database: Database) -> None:
    """The site said it would wait, so the carrier is not late for that bill yet."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    _promise_on(database, invoice, promised_for=date(2026, 4, 20))

    reminders = overdue_reminders(database, site["facility"], as_of=LATE)

    assert reminders == []


def test_a_promise_behind_the_letter_leaves_the_invoice_in_the_list(database: Database) -> None:
    """A promise the carrier did not keep is chased like any other debt."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    _promise_on(database, invoice, promised_for=date(2026, 3, 20))

    reminders = overdue_reminders(database, site["facility"], as_of=LATE)

    assert [line.number for line in reminders[0].lines] == [invoice.number]


def test_a_letter_that_ignores_promises_chases_the_bill_anyway(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    _promise_on(database, invoice, promised_for=date(2026, 4, 20))

    reminders = overdue_reminders(database, site["facility"], as_of=LATE, honour_promises=False)

    assert [line.number for line in reminders[0].lines] == [invoice.number]


def _promise_on(database: Database, invoice: Invoice, *, promised_for: date) -> None:
    """Store one open promise against an invoice the way the command would."""

    promise_invoice(
        database,
        invoice.id,
        amount="10.00",
        promised_for=promised_for,
        actor="amira",
        moment=MOMENT,
    )


def test_the_letter_names_the_day_the_carrier_did_not_keep(database: Database) -> None:
    """A carrier who promised and did not pay is a different call from one who never answered."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    _promise_on(database, invoice, promised_for=date(2026, 3, 20))

    reminders = overdue_reminders(database, site["facility"], as_of=LATE)

    assert reminders[0].lines[0].promised_for == date(2026, 3, 20)
    assert "promised 2026-03-20" in render_reminder(
        reminders[0],
        facility=sample_facility(),
        as_of=LATE,
    )


def test_a_bill_with_no_promise_carries_no_promised_day(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    reminders = overdue_reminders(database, site["facility"], as_of=LATE)

    assert reminders[0].lines[0].promised_for is None
