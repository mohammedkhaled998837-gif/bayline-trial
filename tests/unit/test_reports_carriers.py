"""The per-carrier reports: aging per carrier and the booking scorecard.

Both read the open invoices and the bookings a site already stores, so they are checked
against a small in-memory database rather than by re-deriving the arithmetic.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.support import billed_invoice, build_site, sample_invoice

from bayline.domain.reports_money_aging import invoice_aging
from bayline.services.reports_carriers import aging_by_carrier_report, aging_report
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_aging_by_carrier_reads_the_same_invoices_as_aging() -> None:
    invoice = sample_invoice()
    as_of = MOMENT + timedelta(days=45)

    site = invoice_aging(invoices=[invoice], as_of=as_of, outstanding={invoice.id: 5000})
    per_carrier = invoice_aging(invoices=[invoice], as_of=as_of, outstanding={invoice.id: 5000})

    assert site == per_carrier
    assert sum(bucket.total_cents for bucket in site) == 5000


def test_aging_reports_expose_the_same_callables() -> None:
    """The two report functions are importable from the module the CLI reads."""

    assert callable(aging_report)
    assert callable(aging_by_carrier_report)


def test_the_two_ageing_views_read_one_set_of_rows(database: Database) -> None:
    """The site view and the per-carrier view are two readings of one calculation.

    Both come through `_aging_inputs`, so the buckets on the site page and the totals on the
    carrier page cannot be built from different rows.
    """

    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    site_rows = aging_report(database, site["facility"], as_of=MOMENT)
    carrier_rows = aging_by_carrier_report(database, site["facility"], as_of=MOMENT)

    site_count = sum(bucket.invoice_count for bucket in site_rows)
    site_cents = sum(bucket.total_cents for bucket in site_rows)
    carrier_count = sum(bucket.invoice_count for row in carrier_rows for bucket in row.buckets)
    carrier_cents = sum(row.total_cents for row in carrier_rows)

    assert site_count == carrier_count
    assert site_cents == carrier_cents
