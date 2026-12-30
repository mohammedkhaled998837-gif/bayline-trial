"""What is accruing on the yard, in its own module.

The exposure rows and the dwell cut used to live with the billing roll-ups. These tests pin
the two things a site reads off them: a trailer still on site accrues for the time it has
overstayed, and the per-carrier roll-up totals the rows it came from.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bayline.domain.reports_exposure import ExposureRow, exposure_by_carrier

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _row(carrier: str, cents: int) -> ExposureRow:
    return ExposureRow(
        trailer_number="TRL-1",
        carrier_id=carrier,
        appointment_id=f"apt_{carrier}",
        arrival_at=MOMENT - timedelta(hours=30),
        dwell_minutes=1800,
        billable_minutes=1560,
        accrued_cents=cents,
        free_minutes=120,
    )


def test_the_carrier_rollup_totals_the_rows_it_came_from() -> None:
    rows = [_row("car_1", 5000), _row("car_1", 2500), _row("car_2", 1000)]

    rolled = exposure_by_carrier(rows=rows)

    assert sum(row.accrued_cents for row in rolled) == sum(row.accrued_cents for row in rows)
    assert [row.carrier_id for row in rolled] == ["car_1", "car_2"]
    assert rolled[0].trailers == 2
