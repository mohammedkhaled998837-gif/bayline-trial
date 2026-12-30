"""The due calendar, in its own module.

The due rows and their two views used to live with the other money rows. These tests pin the
two things the forward window depends on: a month adds up the rows that fall in it, and the
per-carrier roll-up totals the same rows.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.reports_money_due import DueRow, due_by_carrier, due_by_month

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _rows() -> list[DueRow]:
    return [
        DueRow(
            invoice_id="inv_1",
            number="NORTH-1",
            carrier_id="car_1",
            due_at=datetime(2026, 3, 20, 9, 0, tzinfo=timezone.utc),
            days_until=18,
            outstanding_cents=4000,
        ),
        DueRow(
            invoice_id="inv_2",
            number="NORTH-2",
            carrier_id="car_2",
            due_at=datetime(2026, 4, 2, 9, 0, tzinfo=timezone.utc),
            days_until=31,
            outstanding_cents=6000,
        ),
    ]


def test_the_months_add_up_the_rows_that_fall_in_them() -> None:
    months = due_by_month(rows=_rows(), zone="UTC")

    assert [(month.month_start.isoformat(), month.due_cents) for month in months] == [
        ("2026-03-01", 4000),
        ("2026-04-01", 6000),
    ]


def test_the_carrier_rollup_totals_the_same_rows() -> None:
    rows = _rows()

    carriers = due_by_carrier(rows=rows)

    assert sum(carrier.total_cents for carrier in carriers) == sum(
        row.outstanding_cents for row in rows
    )
    assert [carrier.carrier_id for carrier in carriers] == ["car_1", "car_2"]
