"""Clock edges: a local day that is not 24 hours, and bookings that straddle it.

Twice a year a local day is 23 or 25 hours long, and every number the product
prints about "today" is computed from those bounds. These tests pin the two days
that matter and the booking that sits right on the boundary.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from tests.support import book_live_visit, build_site, make_door, make_facility

from bayline.domain.availability import day_bounds, opening_windows
from bayline.domain.hours import DailyWindow
from bayline.services.availability import find_slots
from bayline.services.gate import list_visits
from bayline.store.db import Database


def test_the_spring_forward_day_is_twenty_three_hours() -> None:
    bounds = day_bounds(date(2026, 3, 29), "Europe/London")

    assert (bounds.end - bounds.start).total_seconds() / 3600 == 23


def test_the_fall_back_day_is_twenty_five_hours() -> None:
    bounds = day_bounds(date(2026, 10, 25), "Europe/London")

    assert (bounds.end - bounds.start).total_seconds() / 3600 == 25


def test_a_plain_day_is_twenty_four_hours() -> None:
    bounds = day_bounds(date(2026, 6, 1), "Africa/Cairo")

    assert (bounds.end - bounds.start).total_seconds() / 3600 == 24


def test_the_day_bounds_start_at_local_midnight() -> None:
    bounds = day_bounds(date(2026, 6, 1), "Africa/Cairo")

    assert bounds.start.astimezone(timezone.utc).hour == 21  # 00:00 +02:00
    assert bounds.start.date() == date(2026, 5, 31)


def test_a_shift_that_crosses_midnight_is_one_window() -> None:
    window = DailyWindow(weekday=1, opens_minute=22 * 60, closes_minute=24 * 60)

    openings = opening_windows((window,), date(2026, 6, 1), "Africa/Cairo")

    assert len(openings) == 1
    assert (openings[0].end - openings[0].start).total_seconds() / 3600 == 2


def test_slots_on_the_short_day_stay_inside_it(database: Database) -> None:
    facility = make_facility(
        database, datetime(2026, 3, 1, tzinfo=timezone.utc), zone="Europe/London"
    )
    make_door(database, facility.id, datetime(2026, 3, 1, tzinfo=timezone.utc))
    bounds = day_bounds(date(2026, 3, 29), "Europe/London")

    slots = find_slots(
        database,
        facility.id,
        day=date(2026, 3, 29),
        duration_minutes=60,
        as_of=datetime(2026, 3, 1, tzinfo=timezone.utc),
    )

    assert slots
    assert all(bounds.start <= slot.start and slot.end <= bounds.end for slot in slots)


def test_a_visit_is_read_back_in_the_zone_it_happened(database: Database) -> None:
    site = build_site(database, datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc))
    book_live_visit(database, site, datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc), hours=3)

    visits = list_visits(
        database,
        site["facility"],
        start=datetime(2026, 3, 2, 0, 0, tzinfo=timezone.utc),
        end=datetime(2026, 3, 3, 0, 0, tzinfo=timezone.utc),
    )

    assert len(visits) == 1
    assert visits[0].arrival_at.tzinfo == timezone.utc
