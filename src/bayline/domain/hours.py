"""Operating hours: when a facility accepts trucks.

Hours are stored as minutes from midnight in the facility's own wall clock, one
window per ISO weekday, because that is how a site manager writes them on the
board. A facility with no hours configured is open around the clock, which keeps
existing sites working unchanged.

The rule enforced at booking time is deliberately simple and strict: an
appointment must start and end inside one opening window on the same local day.
A window that runs past closing time is refused rather than silently truncated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from bayline.errors import validation_failure

MINUTES_PER_DAY = 24 * 60
WEEKDAY_NAMES = {
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
    6: "Saturday",
    7: "Sunday",
}


@dataclass(frozen=True, slots=True)
class DailyWindow:
    """One opening window on one weekday, in local minutes from midnight."""

    weekday: int
    opens_minute: int
    closes_minute: int

    def __post_init__(self) -> None:
        if not 1 <= self.weekday <= 7:
            raise validation_failure("weekday", "must be between 1 (Monday) and 7 (Sunday)")
        for field, value in (
            ("opens_minute", self.opens_minute),
            ("closes_minute", self.closes_minute),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise validation_failure(field, "must be an integer")
            if not 0 <= value <= MINUTES_PER_DAY:
                raise validation_failure(field, "must be a minute of the day")
        if self.closes_minute <= self.opens_minute:
            raise validation_failure("closes_minute", "must be after opens_minute")

    @property
    def label(self) -> str:
        """The window as ``HH:MM-HH:MM`` for a human reader."""

        return f"{_clock(self.opens_minute)}-{_clock(self.closes_minute)}"


def _clock(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours:02d}:{remainder:02d}"


def parse_clock(text: str, *, field: str = "time") -> int:
    """Parse ``HH:MM`` into minutes from midnight."""

    if not isinstance(text, str):
        raise validation_failure(field, "must be a string")
    body = text.strip()
    if len(body) != 5 or body[2] != ":":
        raise validation_failure(field, "must look like HH:MM")
    hours_text, minutes_text = body[:2], body[3:]
    if not (hours_text.isdigit() and minutes_text.isdigit()):
        raise validation_failure(field, "must look like HH:MM")
    hours, minutes = int(hours_text), int(minutes_text)
    if hours > 24 or minutes > 59:
        raise validation_failure(field, "is not a valid time of day")
    total = hours * 60 + minutes
    if total > MINUTES_PER_DAY:
        raise validation_failure(field, "is not a valid time of day")
    return total


def parse_window(text: str) -> DailyWindow:
    """Parse ``06:00-14:00`` plus a weekday prefix into a window."""

    body = text.strip()
    weekday_text, separator, rest = body.partition("=")
    if not separator:
        raise validation_failure("hours", "must look like WEEKDAY=HH:MM-HH:MM")
    opens_text, dash, closes_text = rest.partition("-")
    if not dash:
        raise validation_failure("hours", "must look like WEEKDAY=HH:MM-HH:MM")
    return DailyWindow(
        weekday=_weekday(weekday_text),
        opens_minute=parse_clock(opens_text, field="opens"),
        closes_minute=parse_clock(closes_text, field="closes"),
    )


def _weekday(text: str) -> int:
    body = text.strip().lower()
    for number, name in WEEKDAY_NAMES.items():
        if body == name.lower() or body == name[:3].lower() or body == str(number):
            return number
    raise validation_failure("weekday", "must be Monday..Sunday, a three-letter name or 1..7")


def covers(window: DailyWindow, start: datetime, end: datetime, zone: str) -> bool:
    """Report whether a half-open instant window fits inside one opening window."""

    local_zone = ZoneInfo(zone)
    local_start = start.astimezone(local_zone)
    local_end = end.astimezone(local_zone)
    if local_start.date() != local_end.date():
        return False
    if local_start.isoweekday() != window.weekday:
        return False
    start_minute = local_start.hour * 60 + local_start.minute
    end_minute = local_end.hour * 60 + local_end.minute
    if end_minute == 0 and local_end.hour == 0 and local_end.minute == 0:
        end_minute = MINUTES_PER_DAY
    return window.opens_minute <= start_minute and end_minute <= window.closes_minute


def windows_overlap(first: DailyWindow, second: DailyWindow) -> bool:
    """Report whether two windows on the same weekday share any minute."""

    if first.weekday != second.weekday:
        return False
    return first.opens_minute < second.closes_minute and second.opens_minute < first.closes_minute


def validate_windows(windows: tuple[DailyWindow, ...]) -> tuple[DailyWindow, ...]:
    """Refuse two opening windows on one weekday that overlap."""

    for index, first in enumerate(windows):
        for second in windows[index + 1 :]:
            if windows_overlap(first, second):
                raise validation_failure(
                    "hours",
                    f"windows {first.label} and {second.label} on weekday {first.weekday} overlap",
                )
    return windows


def covering_window(
    windows: tuple[DailyWindow, ...], start: datetime, end: datetime, zone: str
) -> DailyWindow | None:
    """The configured window that contains the appointment, if any."""

    for window in windows:
        if covers(window, start, end, zone):
            return window
    return None
