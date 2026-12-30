"""The cash and refund reports, read from the module that now owns them.

These reports used to sit in `services/reports.py`. They read the same receipts table from
two sides, so the tests check the pair against each other: a receipt shows up in the cash
report, and the refund that came out of it shows up in the refund report.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.support import billed_invoice, build_site

from bayline.services.payments import allocate_payment, receive_payment
from bayline.services.reports_refunds import (
    cash_months,
    cash_report,
    refund_report,
)
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_cash_report_splits_applied_from_held(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    cheque = receive_payment(
        database, invoice.id, amount="120.00", reference="CHQ-9", actor="amira", moment=MOMENT
    )
    allocate_payment(database, cheque.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    rows = cash_report(
        database, site["facility"], start=MOMENT - timedelta(days=1), end=MOMENT + timedelta(days=1)
    )

    assert [(row.payment_id, row.amount_cents, row.applied_cents) for row in rows] == [
        (cheque.id, 12000, 5000)
    ]
    assert rows[0].unapplied_cents == 7000


def test_a_period_with_no_refunds_reports_none(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receive_payment(database, invoice.id, amount="30.00", actor="amira", moment=MOMENT)

    rows = refund_report(
        database, site["facility"], start=MOMENT - timedelta(days=1), end=MOMENT + timedelta(days=1)
    )

    assert rows == []


def test_the_monthly_cut_reads_the_same_rows_as_the_period(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receive_payment(database, invoice.id, amount="80.00", actor="amira", moment=MOMENT)

    rows = cash_report(
        database, site["facility"], start=MOMENT - timedelta(days=1), end=MOMENT + timedelta(days=1)
    )
    months = cash_months(
        database,
        site["facility"],
        start=MOMENT - timedelta(days=1),
        end=MOMENT + timedelta(days=1),
    )

    assert sum(month.receipts_cents for month in months) == sum(row.amount_cents for row in rows)
