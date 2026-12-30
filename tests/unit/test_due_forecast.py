"""The due calendar read forward: what falls due, and which month it lands in.

`report due` prints one row per invoice; a window long enough to cross a month boundary is a
forecast, and a forecast is read month by month. These tests pin the sum against the rows it
came from.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.finance import LateCharge, LateInvoice, late_by_month
from bayline.domain.reports_money_due import (
    DueRow,
    due_by_month,
)

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_due_calendar_can_be_read_month_by_month() -> None:
    rows = [
        DueRow(
            invoice_id="inv_1",
            number="NORTH-2026-00001",
            carrier_id="car_1",
            due_at=datetime(2026, 3, 31, 9, 0, tzinfo=timezone.utc),
            days_until=3,
            outstanding_cents=5000,
        ),
        DueRow(
            invoice_id="inv_2",
            number="NORTH-2026-00002",
            carrier_id="car_2",
            due_at=datetime(2026, 4, 2, 9, 0, tzinfo=timezone.utc),
            days_until=5,
            outstanding_cents=2500,
        ),
        DueRow(
            invoice_id="inv_3",
            number="NORTH-2026-00003",
            carrier_id="car_2",
            due_at=datetime(2026, 4, 20, 9, 0, tzinfo=timezone.utc),
            days_until=23,
            outstanding_cents=1500,
        ),
    ]

    months = due_by_month(rows=rows, zone="UTC")

    assert [
        (month.month_start.isoformat(), month.invoices, month.due_cents) for month in months
    ] == [("2026-03-01", 1, 5000), ("2026-04-01", 2, 4000)]


def test_the_forecast_adds_up_to_the_due_list() -> None:
    rows = [
        DueRow(
            invoice_id="inv_1",
            number="NORTH-2026-00001",
            carrier_id="car_1",
            due_at=datetime(2026, 3, 31, 23, 40, tzinfo=timezone.utc),
            days_until=3,
            outstanding_cents=5000,
        )
    ]

    months = due_by_month(rows=rows, zone="Asia/Tokyo")

    assert sum(month.due_cents for month in months) == 5000
    assert months[0].month_start.isoformat() == "2026-04-01"


def test_late_money_is_grouped_by_the_month_the_bills_fell_due() -> None:
    carrier = LateCharge(
        carrier_id="car_1",
        invoices=(
            LateInvoice(
                invoice_id="inv_1",
                number="NORTH-2026-00001",
                carrier_id="car_1",
                due_at=datetime(2026, 2, 27, 9, 0, tzinfo=timezone.utc),
                days_late=10,
                outstanding_cents=5000,
                charge_cents=100,
            ),
            LateInvoice(
                invoice_id="inv_2",
                number="NORTH-2026-00002",
                carrier_id="car_1",
                due_at=datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc),
                days_late=5,
                outstanding_cents=2500,
                charge_cents=50,
            ),
            LateInvoice(
                invoice_id="inv_3",
                number="NORTH-2026-00003",
                carrier_id="car_1",
                due_at=datetime(2026, 3, 20, 9, 0, tzinfo=timezone.utc),
                days_late=1,
                outstanding_cents=1000,
                charge_cents=10,
            ),
        ),
    )

    months = late_by_month(rows=[carrier], zone="UTC")

    assert [
        (month.month_start.isoformat(), month.invoices, month.outstanding_cents, month.charge_cents)
        for month in months
    ] == [("2026-02-01", 1, 5000, 100), ("2026-03-01", 2, 3500, 60)]


def test_the_late_months_add_up_to_the_carriers() -> None:
    carrier = LateCharge(
        carrier_id="car_1",
        invoices=(
            LateInvoice(
                invoice_id="inv_1",
                number="NORTH-2026-00001",
                carrier_id="car_1",
                due_at=datetime(2026, 2, 27, 9, 0, tzinfo=timezone.utc),
                days_late=10,
                outstanding_cents=5000,
                charge_cents=100,
            ),
        ),
    )

    months = late_by_month(rows=[carrier], zone="UTC")

    assert sum(month.outstanding_cents for month in months) == carrier.outstanding_cents
    assert sum(month.charge_cents for month in months) == carrier.charge_cents
