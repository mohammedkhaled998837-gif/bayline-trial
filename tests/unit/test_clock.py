"""Instant parsing, rendering and window arithmetic."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from bayline.clock import (
    TimeWindow,
    elapsed_minutes,
    format_instant,
    format_local,
    parse_instant,
    parse_local_instant,
    whole_minutes,
)
from bayline.errors import ValidationError


def test_parse_instant_accepts_z_and_offsets() -> None:
    assert parse_instant("2026-01-05T08:00:00Z") == datetime(2026, 1, 5, 8, tzinfo=timezone.utc)
    assert parse_instant("2026-01-05T10:00:00+02:00") == datetime(
        2026, 1, 5, 8, tzinfo=timezone.utc
    )
    assert parse_instant("2026-01-05T08:00:00.500000Z").microsecond == 500000


@pytest.mark.parametrize("text", ["", "  ", "2026-01-05", "2026-01-05T08:00:00", "nonsense"])
def test_parse_instant_refuses_naive_or_malformed_values(text: str) -> None:
    with pytest.raises(ValidationError):
        parse_instant(text)


def test_parse_local_instant_interprets_wall_clock_in_the_given_zone() -> None:
    moment = parse_local_instant("2026-01-05T08:00:00", "Africa/Cairo")

    assert moment == datetime(2026, 1, 5, 6, tzinfo=timezone.utc)
    assert format_local(moment, "Africa/Cairo") == "2026-01-05T08:00:00+02:00"


def test_parse_local_instant_keeps_an_explicit_offset() -> None:
    moment = parse_local_instant("2026-01-05T08:00:00+00:00", "Africa/Cairo")

    assert moment == datetime(2026, 1, 5, 8, tzinfo=timezone.utc)


def test_parse_local_instant_refuses_an_unknown_zone() -> None:
    with pytest.raises(ValidationError) as raised:
        parse_local_instant("2026-01-05T08:00:00", "Mars/Olympus")

    assert raised.value.details[0].field == "timezone"


def test_format_instant_renders_utc_with_a_z_suffix() -> None:
    moment = datetime(2026, 1, 5, 8, 0, 0, tzinfo=timezone(timedelta(hours=2)))

    assert format_instant(moment) == "2026-01-05T06:00:00Z"


def test_format_instant_refuses_a_naive_datetime() -> None:
    with pytest.raises(ValidationError):
        format_instant(datetime(2026, 1, 5, 8, 0, 0))


def test_elapsed_and_whole_minutes() -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)

    assert elapsed_minutes(start, start + timedelta(minutes=90, seconds=30)) == 90.5
    assert whole_minutes(start, start + timedelta(minutes=90, seconds=30)) == 90


def test_window_rejects_an_empty_or_reversed_interval() -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)

    with pytest.raises(ValidationError):
        TimeWindow(start=start, end=start)
    with pytest.raises(ValidationError):
        TimeWindow(start=start, end=start - timedelta(hours=1))


def test_window_is_half_open() -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
    window = TimeWindow(start=start, end=start + timedelta(hours=2))

    assert window.contains(start)
    assert not window.contains(window.end)
    assert window.minutes == 120


def test_window_overlap_and_intersection() -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
    first = TimeWindow(start=start, end=start + timedelta(hours=2))
    second = TimeWindow(start=start + timedelta(hours=1), end=start + timedelta(hours=3))
    third = TimeWindow(start=start + timedelta(hours=2), end=start + timedelta(hours=4))

    assert first.overlaps(second)
    assert not first.overlaps(third)
    assert first.intersection(second) == TimeWindow(
        start=start + timedelta(hours=1), end=start + timedelta(hours=2)
    )
    assert first.intersection(third) is None


def test_window_union_requires_contact() -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
    first = TimeWindow(start=start, end=start + timedelta(hours=1))
    touching = TimeWindow(start=start + timedelta(hours=1), end=start + timedelta(hours=2))
    apart = TimeWindow(start=start + timedelta(hours=3), end=start + timedelta(hours=4))

    assert first.union(touching) == TimeWindow(start=start, end=start + timedelta(hours=2))
    with pytest.raises(ValidationError):
        first.union(apart)


def test_window_shift_moves_both_ends() -> None:
    start = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
    window = TimeWindow(start=start, end=start + timedelta(hours=1))

    assert window.shift(30) == TimeWindow(
        start=start + timedelta(minutes=30), end=start + timedelta(minutes=90)
    )
