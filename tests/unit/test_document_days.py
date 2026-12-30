"""The dates a page prints, read in the site's calendar rather than in UTC.

A carrier reads the sheet, not the database: a March period printed as the last of February
is a bill the carrier can argue about, and a page printed at one in the morning carrying
yesterday's date is a page nobody can file.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.documents_lists import (
    InvoiceListLine,
    render_disputes_by_carrier,
    render_disputes_by_month,
    render_invoice_list,
    render_open_disputes,
)
from bayline.domain.facilities import Facility

CAIRO = "Africa/Cairo"


def _facility() -> Facility:
    return Facility(
        id="fac_1",
        code="CAI",
        name="Cairo yard",
        timezone=CAIRO,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _row() -> InvoiceListLine:
    return InvoiceListLine(
        number="NORTH-2026-00001",
        period_start=datetime(2026, 2, 28, 22, 0, tzinfo=timezone.utc),
        period_end=datetime(2026, 3, 31, 21, 0, tzinfo=timezone.utc),
        status="issued",
        total_cents=5000,
        outstanding_cents=5000,
        lines=1,
    )


def test_a_march_period_is_printed_as_march() -> None:
    page = render_invoice_list([_row()], facility=_facility(), title="all", zone=CAIRO)

    assert "2026-03-01 to 2026-03-31" in page
    assert "2026-02-28" not in page


def test_a_page_printed_just_after_midnight_carries_that_day() -> None:
    page = render_invoice_list(
        [_row()],
        facility=_facility(),
        title="all",
        zone=CAIRO,
        as_of=datetime(2026, 6, 1, 21, 30, tzinfo=timezone.utc),
    )

    assert "Printed" in page
    assert "2026-06-02" in page


def test_the_disputes_pages_print_the_site_day_too() -> None:
    """Every page that says when it was printed says the day the site was on."""

    late = datetime(2026, 6, 1, 21, 30, tzinfo=timezone.utc)

    open_page = render_open_disputes([], heading="all", title="all", as_of=late, zone=CAIRO)
    month_page = render_disputes_by_month([], heading="all", as_of=late, zone=CAIRO)
    carrier_page = render_disputes_by_carrier([], heading="all", as_of=late, zone=CAIRO)

    for page in (open_page, month_page, carrier_page):
        assert "2026-06-02" in page
        assert "2026-06-01" not in page
