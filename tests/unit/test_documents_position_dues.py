"""The owed-money pages on their own: the forecast, the late months and the cash months.

These pages used to share a module with the held-money and portfolio pages. Moving them
out is only safe if they still print the same figures, so each test reads one page and
checks the money it shows.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from bayline.domain.documents_position_dues import (
    render_cash_months,
    render_due_carriers,
    render_due_forecast,
    render_late_months,
)
from bayline.domain.facilities import Facility
from bayline.domain.finance import LateMonth
from bayline.domain.reports_money_cash import MonthSlice
from bayline.domain.reports_money_due import (
    DueCarrier,
    DueMonth,
)

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)
FACILITY = Facility(
    id="fac_1",
    code="NORTH",
    name="North Dock",
    timezone="UTC",
    created_at=MOMENT,
    updated_at=MOMENT,
)


def test_the_forecast_page_shows_each_month_and_the_total() -> None:
    months = [
        DueMonth(month_start=date(2026, 3, 1), invoices=1, due_cents=5000),
        DueMonth(month_start=date(2026, 4, 1), invoices=2, due_cents=4000),
    ]

    page = render_due_forecast(months, facility=FACILITY, as_of=MOMENT, within_days=30)

    assert "$50.00" in page
    assert "$40.00" in page
    assert "$90.00" in page
    assert "2026-03" in page
    assert "2026-04" in page


def test_the_late_page_carries_the_rate_it_charged() -> None:
    months = [
        LateMonth(
            month_start=date(2026, 1, 1), invoices=2, outstanding_cents=12000, charge_cents=600
        )
    ]

    page = render_late_months(months, facility=FACILITY, as_of=MOMENT, rate_text="1.5% a month")

    assert "$120.00" in page
    assert "$6.00" in page
    assert "1.5% a month" in page


def test_the_carrier_sheet_names_the_carrier_it_owes() -> None:
    carriers = [
        DueCarrier(carrier_id="car_1", invoices=2, total_cents=7500, soonest_days_until=3),
    ]

    page = render_due_carriers(
        carriers,
        facility=FACILITY,
        as_of=MOMENT,
        within_days=30,
        names={"car_1": "Delta Freight"},
    )

    assert "Delta Freight" in page
    assert "$75.00" in page


def test_the_cash_page_nets_the_refunds_out_of_the_month() -> None:
    months = [
        MonthSlice(
            month_start=date(2026, 3, 1),
            receipts_cents=9000,
            refunds_cents=1500,
            held_cents=500,
        )
    ]

    page = render_cash_months(
        months,
        facility=FACILITY,
        start=MOMENT,
        end=datetime(2026, 3, 31, 9, 0, tzinfo=timezone.utc),
    )

    assert "$90.00" in page
    assert "$15.00" in page
    assert "$75.00" in page
