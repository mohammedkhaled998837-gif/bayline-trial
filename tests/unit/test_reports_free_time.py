"""The free window a contract buys, and what each finished stay did with it.

A trailer inside its window cost nothing and still used the window; one that overstayed used
all of it and more. These pin the edges a bill argument turns on.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.reports_free_time import (
    FreeTimeVisit,
    free_time_by_carrier,
    free_time_months,
)
from bayline.services.reports_free_time import free_time_csv

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _visit(carrier: str, dwell: int, free: int) -> FreeTimeVisit:
    return FreeTimeVisit(
        trailer_number=f"TRL-{dwell}",
        carrier_id=carrier,
        arrival_at=MOMENT,
        dwell_minutes=dwell,
        free_minutes=free,
    )


def test_a_stay_inside_its_window_overstayed_nothing() -> None:
    row = _visit("car_1", dwell=90, free=120)

    assert row.minutes_over_free == 0
    assert not row.overstayed


def test_a_stay_exactly_at_its_window_is_still_inside_it() -> None:
    row = _visit("car_1", dwell=120, free=120)

    assert row.minutes_over_free == 0


def test_the_window_is_counted_once_for_each_stay() -> None:
    rows = [_visit("car_1", 90, 120), _visit("car_1", 300, 120)]

    rolled = free_time_by_carrier(rows)[0]

    assert rolled.visits == 2
    assert rolled.free_minutes == 240
    assert rolled.minutes_over_free == 180
    assert rolled.overstayed_visits == 1
    assert rolled.overstayed_share == 0.5


def test_a_carrier_with_no_finished_stay_is_not_a_row_of_zeroes() -> None:
    assert free_time_by_carrier([]) == []


def test_the_busiest_account_comes_first() -> None:
    rows = [
        _visit("car_2", 60, 60),
        _visit("car_1", 60, 60),
        _visit("car_1", 90, 60),
    ]

    rolled = free_time_by_carrier(rows)

    assert [row.carrier_id for row in rolled] == ["car_1", "car_2"]


def test_the_csv_carries_the_share_a_bookkeeper_reads() -> None:
    """The export says the share, so nobody divides two columns by hand to argue a bill."""

    rolled = free_time_by_carrier([_visit("car_1", 300, 120), _visit("car_1", 60, 120)])

    lines = free_time_csv(rolled).splitlines()

    assert lines[0].startswith("carrier_id,visits,overstayed_visits,overstayed_share")
    assert lines[1].split(",")[3] == "0.500"


def test_the_month_cut_names_the_month_the_trailer_arrived() -> None:
    """A trailer that came in on the last of March is March's arrival, whatever day it left."""

    rows = [
        FreeTimeVisit("TRL-1", "car_1", datetime(2026, 3, 31, 22, tzinfo=timezone.utc), 300, 120),
        FreeTimeVisit("TRL-2", "car_1", datetime(2026, 4, 2, 8, tzinfo=timezone.utc), 60, 120),
    ]

    months = free_time_months(rows, zone="UTC")

    assert [month.month_start.isoformat() for month in months] == ["2026-03-01", "2026-04-01"]
    assert months[0].overstayed_visits == 1
    assert months[1].minutes_over_free == 0
