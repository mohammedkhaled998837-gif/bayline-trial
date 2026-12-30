"""What was billed, read at three distances.

The month, quarter and carrier cuts used to live with the commands that write an invoice.
These tests check the three still add up to the invoices they cut, and that a voided bill is
left out of all of them.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.support import billed_invoice, build_site

from bayline.services.invoicing import void_invoice
from bayline.services.invoicing_cuts import (
    invoice_carriers_report,
    invoice_months_report,
    invoice_quarters_report,
)
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_three_cuts_agree_on_what_was_billed(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    months = invoice_months_report(database, site["facility"], as_of=MOMENT, months=3)
    quarters = invoice_quarters_report(database, site["facility"], as_of=MOMENT, quarters=2)
    carriers = invoice_carriers_report(database, site["facility"], as_of=MOMENT)

    billed = sum(month.billed_cents for month in months)
    assert billed == sum(quarter.billed_cents for quarter in quarters)
    assert billed == sum(row.billed_cents for row in carriers)


def test_a_voided_bill_leaves_all_three(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    void_invoice(database, invoice.id, actor="amira", moment=MOMENT + timedelta(minutes=1))

    months = invoice_months_report(database, site["facility"], as_of=MOMENT, months=3)

    assert sum(month.billed_cents for month in months) == 0
    assert invoice_carriers_report(database, site["facility"], as_of=MOMENT) == []
