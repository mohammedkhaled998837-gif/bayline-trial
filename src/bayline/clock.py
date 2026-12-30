"""Instant and time-window arithmetic.

Instants are timezone-aware UTC datetimes inside the product and are rendered
as ISO 8601 with a trailing ``Z``. Wall-clock time zones belong to the CLI edge
only, so domain rules never depend on where the operator sits.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from bayline.errors import ErrorDetail, ValidationError

UTC = timezone.utc
ONE_MINUTE = timedelta(minutes=1)


def _reject(field: str, reason: str) -> ValidationError:
    return ValidationError(f"{field}: {reason}", details=(ErrorDetail(field=field, reason=reason),))


def parse_instant(text: str, *, field: str = "instant") -> datetime:
    """Parse an ISO 8601 instant into an aware UTC datetime."""

    if not isinstance(text, str):
        raise _reject(field, "must be a string")
    body = text.strip()
    if not body:
        raise _reject(field, "must not be blank")
    if body.endswith(("Z", "z")):
        body = body[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(body)
    except ValueError as exc:
        raise _reject(field, "must be an ISO 8601 date and time") from exc
    if moment.tzinfo is None:
        raise _reject(field, "must carry a UTC offset or Z")
    return moment.astimezone(UTC)


def parse_local_instant(text: str, zone: str, *, field: str = "instant") -> datetime:
    """Parse a wall-clock ISO 8601 instant in ``zone`` and convert it to UTC."""

    if not isinstance(text, str):
        raise _reject(field, "must be a string")
    body = text.strip()
    if not body:
        raise _reject(field, "must not be blank")
    try:
        local_zone = ZoneInfo(zone)
    except (KeyError, ValueError) as exc:
        raise _reject("timezone", "must be an IANA time zone name") from exc
    try:
        moment = datetime.fromisoformat(body)
    except ValueError as exc:
        raise _reject(field, "must be an ISO 8601 date and time") from exc
    if moment.tzinfo is not None:
        return moment.astimezone(UTC)
    return moment.replace(tzinfo=local_zone).astimezone(UTC)


def format_instant(moment: datetime) -> str:
    """Render an aware instant as UTC ISO 8601 with a trailing ``Z``."""

    if moment.tzinfo is None:
        raise _reject("instant", "must carry a UTC offset")
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def format_local(moment: datetime, zone: str) -> str:
    """Render an aware instant as wall-clock ISO 8601 in ``zone``."""

    try:
        local_zone = ZoneInfo(zone)
    except (KeyError, ValueError) as exc:
        raise _reject("timezone", "must be an IANA time zone name") from exc
    if moment.tzinfo is None:
        raise _reject("instant", "must carry a UTC offset")
    return moment.astimezone(local_zone).isoformat(timespec="seconds")


def elapsed_minutes(start: datetime, end: datetime) -> float:
    """Return the exact number of minutes between two aware instants."""

    if start.tzinfo is None or end.tzinfo is None:
        raise _reject("instant", "must carry a UTC offset")
    return (end - start).total_seconds() / 60.0


def whole_minutes(start: datetime, end: datetime) -> int:
    """Return complete minutes between two instants, discarding any remainder."""

    return int(elapsed_minutes(start, end) // 1)


@dataclass(frozen=True, slots=True)
class TimeWindow:
    """A half-open interval ``[start, end)`` in UTC."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise _reject("window", "both ends must carry a UTC offset")
        if self.end <= self.start:
            raise _reject("window", "end must be after start")

    @property
    def minutes(self) -> int:
        """Whole minutes between the two ends."""

        return whole_minutes(self.start, self.end)

    def contains(self, moment: datetime) -> bool:
        """Report whether ``moment`` falls inside the half-open window."""

        return self.start <= moment < self.end

    def overlaps(self, other: TimeWindow) -> bool:
        """Report whether the two windows share any instant."""

        return self.start < other.end and other.start < self.end

    def intersection(self, other: TimeWindow) -> TimeWindow | None:
        """The shared part of the two windows, or nothing when they only touch."""

        start = max(self.start, other.start)
        end = min(self.end, other.end)
        if end <= start:
            return None
        return TimeWindow(start=start, end=end)

    def shift(self, minutes: int) -> TimeWindow:
        """The same window moved by ``minutes``."""

        delta = timedelta(minutes=minutes)
        return TimeWindow(start=self.start + delta, end=self.end + delta)

    def union(self, other: TimeWindow) -> TimeWindow:
        """The window covering both, refusing a gap between them."""

        if not self.overlaps(other) and not (self.end == other.start or other.end == self.start):
            raise _reject("window", "windows are not contiguous or overlapping")
        return TimeWindow(start=min(self.start, other.start), end=max(self.end, other.end))
