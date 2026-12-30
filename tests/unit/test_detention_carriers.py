"""Detention read per carrier, in its own module.

The per-carrier month cut used to live with the site-wide detention roll-ups. These tests
pin the two things a collections sheet depends on: the month is the month the charge fell
due, and the rows add up to the invoices they came from.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.domain.detention_carriers import detention_carrier_months
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_one_invoice_lands_in_the_month_it_fell_due(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    rows = detention_carrier_months(invoices=[invoice], departures={}, zone="UTC")

    assert [(row.carrier_id, row.month_start.isoformat()) for row in rows] == [
        (invoice.carrier_id, "2026-03-01")
    ]


def test_the_rows_add_up_to_the_invoices_behind_them(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    rows = detention_carrier_months(invoices=[invoice], departures={}, zone="UTC")

    assert sum(row.total_cents for row in rows) == invoice.total_cents
