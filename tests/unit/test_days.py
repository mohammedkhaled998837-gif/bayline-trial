"""Which calendar day an instant belongs to, read in a clock rather than in UTC.

A contract that starts at midnight in Cairo is stored as ten in the evening the day before,
in UTC. Printing the stored instant's own date is how a contract comes to read as starting a
day early, so every date a person reads goes through here.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.days import day_of, day_text


def test_midnight_in_cairo_is_the_day_before_in_utc() -> None:
    moment = datetime(2026, 1, 31, 22, 0, tzinfo=timezone.utc)

    assert day_of(moment, "Africa/Cairo").isoformat() == "2026-02-01"
    assert day_of(moment, "UTC").isoformat() == "2026-01-31"


def test_a_day_is_named_the_way_a_table_prints_it() -> None:
    moment = datetime(2026, 1, 31, 22, 0, tzinfo=timezone.utc)

    assert day_text(moment, "Africa/Cairo") == "2026-02-01"


def test_the_clock_is_read_rather_than_the_offset_baked_in() -> None:
    """Cairo keeps daylight saving, so the same wall-clock hour is two offsets a year apart."""

    winter = datetime(2026, 1, 31, 22, 30, tzinfo=timezone.utc)
    summer = datetime(2026, 7, 31, 21, 30, tzinfo=timezone.utc)

    assert day_of(winter, "Africa/Cairo").isoformat() == "2026-02-01"
    assert day_of(summer, "Africa/Cairo").isoformat() == "2026-08-01"
