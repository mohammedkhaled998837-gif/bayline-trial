"""Free-slot search: the arithmetic behind "can I get in at nine?"."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from bayline.clock import TimeWindow
from bayline.domain.availability import (
    Slot,
    day_bounds,
    free_slots,
    merge_runs,
    opening_windows,
)
from bayline.domain.hours import DailyWindow
from bayline.errors import ValidationError

CAIRO = "Africa/Cairo"
MONDAY = date(2026, 3, 2)


def at(hour: int, minute: int = 0) -> datetime:
    """One instant on the Monday under test, in UTC."""

    return datetime(2026, 3, 2, hour, minute, tzinfo=timezone.utc)


def window(start: datetime, minutes: int) -> TimeWindow:
    return TimeWindow(start=start, end=start + timedelta(minutes=minutes))


def test_day_bounds_cover_one_local_day() -> None:
    bounds = day_bounds(MONDAY, CAIRO)
    assert bounds.start == datetime(2026, 3, 1, 22, 0, tzinfo=timezone.utc)
    assert bounds.end - bounds.start == timedelta(hours=24)


def test_a_facility_without_hours_is_open_all_day() -> None:
    assert opening_windows((), MONDAY, CAIRO) == (day_bounds(MONDAY, CAIRO),)


def test_hours_are_matched_to_the_local_weekday() -> None:
    windows = (DailyWindow(1, 360, 840), DailyWindow(2, 360, 840))
    openings = opening_windows(windows, MONDAY, CAIRO)
    assert len(openings) == 1
    assert openings[0].start == datetime(2026, 3, 2, 4, 0, tzinfo=timezone.utc)
    assert openings[0].end == datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)


def test_a_day_with_no_opening_window_offers_nothing() -> None:
    assert opening_windows((DailyWindow(6, 360, 840),), MONDAY, CAIRO) == ()


def test_slots_step_through_an_opening_window() -> None:
    slots = free_slots([window(at(6), 120)], duration_minutes=60, busy={"d1": []})
    assert [slot.start.hour for slot in slots] == [6, 6, 7]
    assert slots[0].free_doors == ("d1",)


def test_a_slot_ending_when_a_booking_starts_is_still_free() -> None:
    slots = free_slots([window(at(6), 180)], duration_minutes=60, busy={"d1": [window(at(7), 60)]})
    starts = [slot.start for slot in slots]
    assert at(6) in starts
    assert at(7) not in starts
    assert at(8) in starts


def test_a_door_free_for_only_part_of_a_slot_is_not_offered() -> None:
    slots = free_slots(
        [window(at(6), 120)], duration_minutes=60, busy={"d1": [window(at(6, 30), 15)]}
    )
    starts = [slot.start for slot in slots]
    assert at(6) not in starts
    assert at(6, 30) not in starts


def test_doors_are_reported_individually() -> None:
    busy = {"d1": [window(at(6), 240)], "d2": []}
    slots = free_slots([window(at(6), 240)], duration_minutes=60, busy=busy)
    assert slots[0].free_doors == ("d2",)


def test_starts_before_the_cutoff_are_skipped() -> None:
    slots = free_slots(
        [window(at(6), 240)], duration_minutes=60, not_before=at(7, 30), busy={"d1": []}
    )
    assert [slot.start for slot in slots] == [at(7, 30), at(8), at(8, 30), at(9)]


def test_a_visit_longer_than_the_opening_window_finds_nothing() -> None:
    assert free_slots([window(at(6), 60)], duration_minutes=90, busy={"d1": []}) == []


@pytest.mark.parametrize(("duration", "step"), [(0, 30), (60, 1), (60, 241)])
def test_impossible_requests_are_refused(duration: int, step: int) -> None:
    with pytest.raises(ValidationError):
        free_slots([window(at(6), 240)], duration_minutes=duration, step_minutes=step)


def test_merging_joins_starts_that_share_their_free_doors() -> None:
    slots = [
        Slot(start=at(6), end=at(7), free_doors=("d1", "d2")),
        Slot(start=at(7), end=at(8), free_doors=("d1", "d2")),
        Slot(start=at(8), end=at(9), free_doors=("d1",)),
    ]
    merged = merge_runs(slots)
    assert [(slot.start, slot.end) for slot in merged] == [(at(6), at(8)), (at(8), at(9))]
    assert merged[0].free_doors == ("d1", "d2")


def test_merging_leaves_a_gap_alone() -> None:
    slots = [
        Slot(start=at(6), end=at(7), free_doors=("d1",)),
        Slot(start=at(7, 30), end=at(8, 30), free_doors=("d1",)),
    ]
    assert len(merge_runs(slots)) == 2
