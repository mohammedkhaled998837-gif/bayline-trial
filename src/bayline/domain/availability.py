"""Free-slot search: which windows a site could still take a trailer in.

A dispatcher asking "can I get a live unload in tomorrow morning?" needs an
answer built from three things the product already knows: the facility's
opening hours, which doors can take that kind of visit, and what is already
booked on them. The arithmetic lives here so the answer is the same whether it
comes from the CLI, a report or an importer.

Every interval is half-open, so a slot that ends exactly when the next booking
starts is free. That is the rule the booking path already enforces, and the
search must not be stricter than the thing it predicts.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from bayline.clock import TimeWindow
from bayline.domain.hours import MINUTES_PER_DAY, DailyWindow
from bayline.errors import validation_failure

DEFAULT_STEP_MINUTES = 30
MIN_STEP_MINUTES = 5
MAX_STEP_MINUTES = 240
DEFAULT_SEARCH_DAYS = 14
MAX_SEARCH_DAYS = 60
MAX_RESULTS = 50


@dataclass(frozen=True, slots=True)
class Slot:
    """One candidate start with the doors that could take it."""

    start: datetime
    end: datetime
    free_doors: tuple[str, ...]

    @property
    def window(self) -> TimeWindow:
        """The slot as an interval."""

        return TimeWindow(start=self.start, end=self.end)


def day_bounds(day: date, zone: str) -> TimeWindow:
    """The UTC window covering one local calendar day at ``zone``.

    The bounds come back in UTC on purpose. Two datetimes carrying the same zone
    subtract as wall-clock time, which would make a spring-forward day look 24
    hours long and quietly overstate the hours a door was available.
    """

    local = ZoneInfo(zone)
    start = datetime.combine(day, time(0, 0), tzinfo=local)
    end = start + timedelta(days=1)
    return TimeWindow(start=start.astimezone(timezone.utc), end=end.astimezone(timezone.utc))


def open_windows(
    windows: Sequence[DailyWindow],
    day: date,
    zone: str,
    *,
    closed: Collection[date] = (),
) -> tuple[TimeWindow, ...]:
    """The windows a facility is actually open for on one day.

    A closed day has none, whatever the weekly hours say, which is the same
    answer the booking path gives when it refuses a trailer that day.
    """

    if day in closed:
        return ()
    return opening_windows(windows, day, zone)


def opening_windows(windows: Sequence[DailyWindow], day: date, zone: str) -> tuple[TimeWindow, ...]:
    """The opening windows that fall on one local day, as UTC instants.

    A facility with no configured hours is open around the clock, which is the
    same default the booking path applies, so the whole local day comes back.
    """

    bounds = day_bounds(day, zone)
    if not windows:
        return (bounds,)
    local = ZoneInfo(zone)
    weekday = day.isoweekday()
    openings: list[TimeWindow] = []
    for window in windows:
        if window.weekday != weekday:
            continue
        opens = datetime.combine(day, time(0, 0), tzinfo=local) + timedelta(
            minutes=window.opens_minute
        )
        closes = datetime.combine(day, time(0, 0), tzinfo=local) + timedelta(
            minutes=min(window.closes_minute, MINUTES_PER_DAY)
        )
        openings.append(
            TimeWindow(start=opens.astimezone(timezone.utc), end=closes.astimezone(timezone.utc))
        )
    openings.sort(key=lambda opening: opening.start)
    return tuple(openings)


def free_slots(
    openings: Iterable[TimeWindow],
    *,
    duration_minutes: int,
    step_minutes: int = DEFAULT_STEP_MINUTES,
    busy: Mapping[str, Sequence[TimeWindow]] | None = None,
    not_before: datetime | None = None,
) -> list[Slot]:
    """Every start time that fits ``duration_minutes`` on at least one door.

    ``busy`` maps a door id to the windows already taken on it. Doors missing
    from the mapping are treated as empty.
    """

    if duration_minutes < 1:
        raise validation_failure("duration", "must be at least one minute")
    if not MIN_STEP_MINUTES <= step_minutes <= MAX_STEP_MINUTES:
        raise validation_failure(
            "step", f"must be between {MIN_STEP_MINUTES} and {MAX_STEP_MINUTES} minutes"
        )
    taken = busy or {}
    length = timedelta(minutes=duration_minutes)
    stride = timedelta(minutes=step_minutes)
    slots: list[Slot] = []
    for opening in openings:
        start = opening.start
        while start + length <= opening.end:
            candidate = TimeWindow(start=start, end=start + length)
            if not_before is not None and candidate.start < not_before:
                start += stride
                continue
            free = tuple(
                door_id
                for door_id, windows in taken.items()
                if not any(window.overlaps(candidate) for window in windows)
            )
            if free:
                slots.append(Slot(start=candidate.start, end=candidate.end, free_doors=free))
            start += stride
    return slots


def merge_runs(slots: Sequence[Slot]) -> list[Slot]:
    """Join back-to-back starts that share the same free doors into one row.

    A morning of half-hour rows that all say the same thing hides the answer,
    so consecutive starts with an identical set of free doors become a single
    range running from the first start to the last end.
    """

    merged: list[Slot] = []
    for slot in slots:
        if merged and merged[-1].free_doors == slot.free_doors and merged[-1].end == slot.start:
            merged[-1] = Slot(start=merged[-1].start, end=slot.end, free_doors=slot.free_doors)
        else:
            merged.append(slot)
    return merged
