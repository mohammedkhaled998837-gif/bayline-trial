"""The write-off report: one reading of the rows, cut two ways.

A site reads this to answer "what did we give up on this month, and who was it", so the
per-carrier figures and the total have to be the same rows.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bayline.domain.reports_write_offs import (
    write_off_months,
    write_offs_between,
    write_offs_by_carrier,
)
from bayline.domain.write_offs import WriteOff

APRIL = (datetime(2026, 4, 1, tzinfo=timezone.utc), datetime(2026, 5, 1, tzinfo=timezone.utc))


def _row(row_id: str, carrier: str, *, day: int, cents: int) -> WriteOff:
    moment = datetime(2026, 4, 1, 9, tzinfo=timezone.utc) + timedelta(days=day - 1)
    return WriteOff(
        id=row_id,
        facility_id="fac_1",
        invoice_id=f"inv_{row_id}",
        carrier_id=carrier,
        amount_cents=cents,
        reason="carrier dissolved",
        written_at=moment,
        created_at=moment,
    )


def test_only_the_window_is_counted() -> None:
    rows = [_row("a", "car_1", day=2, cents=1000), _row("b", "car_1", day=40, cents=500)]

    found = write_offs_between(rows, start=APRIL[0], end=APRIL[1])

    assert [row.id for row in found] == ["a"]


def test_the_carrier_that_cost_the_most_comes_first() -> None:
    rows = [_row("a", "car_1", day=2, cents=1000), _row("b", "car_2", day=3, cents=4000)]

    rolled = write_offs_by_carrier(rows)

    assert [row.carrier_id for row in rolled] == ["car_2", "car_1"]
    assert sum(row.amount_cents for row in rolled) == 5000
    assert rolled[0].oldest == datetime(2026, 4, 3, 9, tzinfo=timezone.utc)


def test_a_month_with_no_write_off_is_not_a_row_of_zeroes() -> None:
    assert write_offs_by_carrier([]) == []


def test_the_month_cut_reads_the_site_clock() -> None:
    """A decision taken just after midnight in Cairo belongs to that day's month."""

    late = WriteOff(
        id="late",
        facility_id="fac_1",
        invoice_id="inv_late",
        carrier_id="car_1",
        amount_cents=700,
        reason="gone",
        written_at=datetime(2026, 3, 31, 22, 30, tzinfo=timezone.utc),
        created_at=datetime(2026, 3, 31, 22, 30, tzinfo=timezone.utc),
    )

    assert write_off_months([late], zone="UTC")[0].month_start.isoformat() == "2026-03-01"
    assert write_off_months([late], zone="Africa/Cairo")[0].month_start.isoformat() == "2026-04-01"
