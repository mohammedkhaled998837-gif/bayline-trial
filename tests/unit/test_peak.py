"""Peak load: booked minutes against the minutes the doors were open.

The report exists to answer a planning question, so the arithmetic has to hold
at the edges too: an hour nobody booked, an hour the site is closed, and a range
that would read more than an operator can act on.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from bayline.clock import TimeWindow
from bayline.domain.peak import HourLoad, hourly_load, local_days
from bayline.errors import ValidationError

CAIRO = "Africa/Cairo"
MONDAY = date(2026, 3, 2)


def at(hour: int, minute: int = 0, day: int = 2) -> datetime:
    """One instant on the day under test, in UTC (Cairo is two hours ahead)."""

    return datetime(2026, 3, day, hour, minute, tzinfo=timezone.utc)


def window(start: datetime, minutes: int) -> TimeWindow:
    return TimeWindow(start=start, end=start + timedelta(minutes=minutes))


def test_open_minutes_are_counted_per_door_and_per_local_hour() -> None:
    load = hourly_load(
        openings={MONDAY: (window(at(6), 120),)},
        door_count=3,
        bookings=(),
        zone=CAIRO,
    )
    assert [row.hour for row in load if row.open_minutes] == [8, 9]
    assert [row.open_minutes for row in load if row.open_minutes] == [180, 180]
    assert all(row.booked_minutes == 0 for row in load)


def test_a_booking_is_counted_in_the_hour_it_falls_in() -> None:
    load = hourly_load(
        openings={MONDAY: (window(at(6), 120),)},
        door_count=1,
        bookings=(window(at(6, 30), 60),),
        zone=CAIRO,
    )
    by_hour = {row.hour: row for row in load}
    assert by_hour[8].booked_minutes == 30
    assert by_hour[9].booked_minutes == 30
    assert by_hour[8].use_percent == 50


def test_a_day_the_site_is_closed_offers_no_hours() -> None:
    load = hourly_load(openings={MONDAY: ()}, door_count=2, bookings=(), zone=CAIRO)
    assert all(row.open_minutes == 0 for row in load)
    assert all(row.use_percent == 0 for row in load)


def test_a_window_spanning_midnight_lands_on_both_days() -> None:
    days = local_days(at(21), at(3, day=3), CAIRO)
    assert days == (MONDAY, date(2026, 3, 3))


def test_a_range_that_ends_before_it_starts_is_refused() -> None:
    with pytest.raises(ValidationError):
        local_days(at(6), at(6), CAIRO)


def test_a_range_longer_than_a_quarter_is_refused() -> None:
    with pytest.raises(ValidationError):
        local_days(at(0, day=2), datetime(2026, 8, 2, tzinfo=timezone.utc), CAIRO)


def test_the_percentage_is_whole_and_never_divides_by_zero() -> None:
    assert HourLoad(hour=9, open_minutes=0, booked_minutes=30).use_percent == 0
    assert HourLoad(hour=9, open_minutes=60, booked_minutes=59).use_percent == 98


def test_the_hour_share_rounds_a_half_percent_up() -> None:
    """1 of 8 open minutes is 12.5 percent; the report says 13, not 12."""

    assert HourLoad(hour=9, open_minutes=8, booked_minutes=1).use_percent == 13
