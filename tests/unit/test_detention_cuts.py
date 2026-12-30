"""The two cuts of billed detention: the week the trailer left, and the month it left.

Both cuts come from one loop over the same invoice lines, so these tests pin the week view
against the month view: whatever a month says has to be the sum of the weeks inside it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bayline.domain.detention_reports import (
    detention_months,
    detention_weeks,
)
from bayline.domain.invoicing import Invoice, InvoiceLine

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _invoice(
    *,
    number: str = "NORTH-2026-00001",
    status: str = "issued",
    period_start: datetime = MOMENT,
    line_id: str = "inl_1",
    appointment_id: str = "apt_1",
    minutes: int = 1440,
    amount_cents: int = 5000,
) -> Invoice:
    """One issued invoice carrying a single detention line."""

    return Invoice(
        id=f"inv_{line_id}",
        facility_id="fac_a",
        carrier_id="car_1",
        number=number,
        period_start=period_start,
        period_end=period_start + timedelta(days=30),
        status=status,
        issued_at=MOMENT,
        due_at=MOMENT + timedelta(days=30),
        subtotal_cents=amount_cents,
        tax_cents=0,
        total_cents=amount_cents,
        created_at=MOMENT,
        updated_at=MOMENT,
        lines=(
            InvoiceLine(
                id=line_id,
                invoice_id=f"inv_{line_id}",
                appointment_id=appointment_id,
                kind="detention",
                description="Detention beyond free time",
                quantity_minutes=minutes,
                unit_rate_cents=5000,
                amount_cents=amount_cents,
                position=1,
            ),
        ),
    )


def test_detention_is_grouped_by_the_month_the_trailer_left() -> None:
    march = _invoice()
    april = _invoice(
        number="NORTH-2026-00002",
        period_start=MOMENT + timedelta(days=40),
        line_id="inl_2",
        appointment_id="apt_2",
        minutes=2880,
        amount_cents=10000,
    )
    departures = {
        "apt_1": datetime(2026, 3, 31, 23, 40, tzinfo=timezone.utc),
        "apt_2": datetime(2026, 4, 1, 9, 0, tzinfo=timezone.utc),
    }

    months = detention_months(invoices=[march, april], departures=departures, zone="UTC")

    assert [
        (month.month_start.isoformat(), month.lines, month.billable_minutes, month.total_cents)
        for month in months
    ] == [
        ("2026-03-01", 1, 1440, 5000),
        ("2026-04-01", 1, 2880, 10000),
    ]


def test_the_months_add_up_to_the_weeks_inside_them() -> None:
    invoice = _invoice()
    departures = {"apt_1": datetime(2026, 3, 31, 23, 40, tzinfo=timezone.utc)}

    weeks = detention_weeks(invoices=[invoice], departures=departures, zone="UTC")
    months = detention_months(invoices=[invoice], departures=departures, zone="UTC")

    assert sum(week.total_cents for week in weeks) == sum(month.total_cents for month in months)
    assert sum(week.billable_minutes for week in weeks) == sum(
        month.billable_minutes for month in months
    )


def test_a_month_is_cut_in_the_site_clock() -> None:
    invoice = _invoice()
    departures = {"apt_1": datetime(2026, 3, 31, 23, 40, tzinfo=timezone.utc)}

    months = detention_months(invoices=[invoice], departures=departures, zone="Asia/Tokyo")

    assert [month.month_start.isoformat() for month in months] == ["2026-04-01"]


def test_detention_months_skip_invoices_that_do_not_stand() -> None:
    assert detention_months(invoices=[_invoice(status="draft")], departures={}, zone="UTC") == []
    assert detention_months(invoices=[_invoice(status="void")], departures={}, zone="UTC") == []
