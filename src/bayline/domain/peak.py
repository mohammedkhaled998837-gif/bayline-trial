"""How full the doors are, hour by hour.

The question behind "do we need another door on Tuesday mornings" is not a
count of appointments; it is booked minutes against the minutes the doors were
actually open. That arithmetic lives here, in the site's own clock, because
"nine in the morning" means nine there and nowhere else.

Minutes are the unit throughout: a door open for eight hours contributes 480
open minutes, and two trailers on it for an hour contribute 120 booked minutes.
Nothing here writes, so it can be asked as often as a planner likes.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from bayline.clock import TimeWindow
from bayline.errors import validation_failure
from bayline.money import whole_percent_of

HOURS_PER_DAY = 24
DAYS_PER_WEEK = 7
MAX_RANGE_DAYS = 92


@dataclass(frozen=True, slots=True)
class HourLoad:
    """One hour of the local day, summed over every day in the range."""

    hour: int
    open_minutes: int
    booked_minutes: int

    @property
    def use_percent(self) -> int:
        """Booked minutes as a whole percentage of the minutes the doors were open."""

        return whole_percent_of(self.booked_minutes, self.open_minutes)


def local_days(start: datetime, end: datetime, zone: str) -> tuple[date, ...]:
    """Every local day the window touches, refusing a range too long to read.

    A report that spans a year is not a report an operator can act on, and it
    would read every appointment in the site to produce a number nobody uses.
    """

    if end <= start:
        raise validation_failure("end", "must be after the start")
    local = ZoneInfo(zone)
    first = start.astimezone(local).date()
    last = (end - timedelta(microseconds=1)).astimezone(local).date()
    span = (last - first).days + 1
    if span > MAX_RANGE_DAYS:
        raise validation_failure("end", f"at most {MAX_RANGE_DAYS} days")
    return tuple(first + timedelta(days=offset) for offset in range(span))


def hourly_load(
    *,
    openings: Mapping[date, Sequence[TimeWindow]],
    door_count: int,
    bookings: Sequence[TimeWindow],
    zone: str,
) -> tuple[HourLoad, ...]:
    """Open and booked minutes for each hour of the local day, all days summed."""

    return tuple(
        HourLoad(hour=hour, open_minutes=open_minutes[hour], booked_minutes=booked_minutes[hour])
        for hour in range(HOURS_PER_DAY)
        for open_minutes, booked_minutes in (_totals(openings, door_count, bookings, zone),)
    )


def weekday_load(
    *,
    openings: Mapping[date, Sequence[TimeWindow]],
    door_count: int,
    bookings: Sequence[TimeWindow],
    zone: str,
) -> tuple[tuple[int, HourLoad], ...]:
    """The same minutes split by weekday, for the planner asking about Tuesdays.

    A site's Mondays and Saturdays are different businesses, and averaging them
    into one profile hides the morning that actually runs out of doors.
    """

    open_minutes = [[0] * HOURS_PER_DAY for _ in range(DAYS_PER_WEEK)]
    booked_minutes = [[0] * HOURS_PER_DAY for _ in range(DAYS_PER_WEEK)]
    for day, windows in openings.items():
        for window in windows:
            for _, hour, minutes in _hour_slices(window, zone, weekday=day.isoweekday()):
                open_minutes[day.isoweekday() - 1][hour] += minutes * door_count
    for window in bookings:
        for weekday, hour, minutes in _hour_slices(window, zone):
            booked_minutes[weekday - 1][hour] += minutes
    return tuple(
        (
            weekday,
            HourLoad(
                hour=hour,
                open_minutes=open_minutes[weekday - 1][hour],
                booked_minutes=booked_minutes[weekday - 1][hour],
            ),
        )
        for weekday in range(1, DAYS_PER_WEEK + 1)
        for hour in range(HOURS_PER_DAY)
    )


def _totals(
    openings: Mapping[date, Sequence[TimeWindow]],
    door_count: int,
    bookings: Sequence[TimeWindow],
    zone: str,
) -> tuple[list[int], list[int]]:
    """Open and booked minutes per hour of the local day, summed over the range."""

    open_minutes = [0] * HOURS_PER_DAY
    booked_minutes = [0] * HOURS_PER_DAY
    for windows in openings.values():
        for window in windows:
            for _, hour, minutes in _hour_slices(window, zone):
                open_minutes[hour] += minutes * door_count
    for window in bookings:
        for _, hour, minutes in _hour_slices(window, zone):
            booked_minutes[hour] += minutes
    return open_minutes, booked_minutes


def _hour_slices(
    window: TimeWindow, zone: str, *, weekday: int | None = None
) -> Iterator[tuple[int, int, int]]:
    """The minutes of a window that fall in each local hour it touches.

    The walk happens in UTC and asks the site's clock which hour each slice
    belongs to, so a spring-forward morning is short by an hour rather than
    silently counted as a full one.
    """

    local = ZoneInfo(zone)
    cursor = window.start
    while cursor < window.end:
        hour_start = cursor.astimezone(local).replace(minute=0, second=0, microsecond=0)
        boundary = min((hour_start + timedelta(hours=1)).astimezone(timezone.utc), window.end)
        if boundary <= cursor:
            boundary = min(cursor + timedelta(minutes=1), window.end)
        day = hour_start.isoweekday() if weekday is None else weekday
        yield day, hour_start.hour, int((boundary - cursor).total_seconds() // 60)
        cursor = boundary
