"""The morning list: promises whose day passed and whose money never came.

A promise the carrier kept early is still open - nobody closed it - but there is nothing to
call about, so the list leaves it out. The row is written straight to the table here because
the command refuses a promise for a day that has already gone by, which is the right rule for
an operator and the wrong one for a test about yesterday.
"""

from __future__ import annotations

from datetime import date, timedelta

from tests.support import MOMENT, billed_invoice, build_site

from bayline.services.payments import record_payment
from bayline.services.reports_promises import past_their_day
from bayline.store.db import Database

YESTERDAY = MOMENT.date() - timedelta(days=1)


def _promise_row(database: Database, invoice: object, *, promised_for: date) -> None:
    """One open promise, written the way a backfill would."""

    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "promised_for, note, created_at) VALUES ('prm_past', ?, ?, ?, 5000, ?, '', ?)",
            (
                invoice.facility_id,  # type: ignore[attr-defined]
                invoice.id,  # type: ignore[attr-defined]
                invoice.carrier_id,  # type: ignore[attr-defined]
                promised_for.isoformat(),
                MOMENT.isoformat(),
            ),
        )


def test_a_promise_past_its_day_on_an_unpaid_bill_is_on_the_list(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    _promise_row(database, invoice, promised_for=YESTERDAY)

    rows = past_their_day(database, site["facility"], today=MOMENT.date())

    assert [row.invoice_id for row in rows] == [invoice.id]


def test_a_promise_past_its_day_on_a_paid_bill_is_not(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    _promise_row(database, invoice, promised_for=YESTERDAY)
    record_payment(
        database, invoice.id, amount="50.00", reference="EARLY", actor="amira", moment=MOMENT
    )

    rows = past_their_day(database, site["facility"], today=MOMENT.date())

    assert rows == []
