"""Recurring dock bookings: the Tuesday nine o'clock that happens every week.

A template is not an appointment. It names a facility, a carrier, a door, a
visit kind, a local weekday and a local start minute, and it stays a plan until
somebody materialises the week. That split matters: a template that no longer
fits the schedule can be retired without touching the bookings it already
produced, and materialising a week goes through the ordinary booking rules, so
a holiday, a closed door or a double booking refuses exactly as it would for a
hand-typed appointment.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from bayline.domain.appointments import APPOINTMENT_KINDS, MAX_WINDOW_MINUTES, MIN_WINDOW_MINUTES
from bayline.domain.validation import require_choice, require_int, require_text
from bayline.errors import validation_failure

TEMPLATE_STATUSES = ("active", "retired")


@dataclass(frozen=True, slots=True)
class Template:
    """One standing instruction to book the same window every week."""

    id: str
    facility_id: str
    carrier_id: str
    door_id: str | None
    kind: str
    weekday: int
    start_minute: int
    duration_minutes: int
    status: str
    created_at: datetime
    updated_at: datetime

    @property
    def is_active(self) -> bool:
        """Report whether the template still produces bookings."""

        return self.status == "active"

    def window_on(self, day: date, zone: str) -> tuple[datetime, datetime]:
        """The instant window this template means on one local calendar day."""

        local = ZoneInfo(zone)
        start = datetime.combine(day, time(0, 0), tzinfo=local) + timedelta(
            minutes=self.start_minute
        )
        return start, start + timedelta(minutes=self.duration_minutes)


@dataclass(frozen=True, slots=True)
class TemplateDraft:
    """Validated values for a template that does not exist yet."""

    facility_id: str
    carrier_id: str
    door_id: str | None
    kind: str
    weekday: int
    start_minute: int
    duration_minutes: int


def draft_template(
    *,
    facility_id: object,
    carrier_id: object,
    door_id: object,
    kind: object,
    weekday: object,
    start_minute: object,
    duration_minutes: object,
) -> TemplateDraft:
    """Validate operator input for a new recurring booking."""

    return TemplateDraft(
        facility_id=require_text(facility_id, "facility"),
        carrier_id=require_text(carrier_id, "carrier"),
        door_id=None if door_id is None else require_text(door_id, "door"),
        kind=require_choice(kind, "kind", APPOINTMENT_KINDS),
        weekday=require_int(weekday, "weekday", minimum=1, maximum=7),
        start_minute=require_int(start_minute, "start", minimum=0, maximum=24 * 60 - 1),
        duration_minutes=require_int(
            duration_minutes,
            "duration",
            minimum=MIN_WINDOW_MINUTES,
            maximum=MAX_WINDOW_MINUTES,
        ),
    )


def retire(template: Template, *, moment: datetime) -> Template:
    """Stop a template producing bookings, leaving its history alone."""

    if template.status == "retired":
        raise validation_failure("status", "is already retired")
    return replace(template, status="retired", updated_at=moment)


def week_dates(week_start: date) -> tuple[date, ...]:
    """The seven local days of the week that starts on ``week_start``."""

    return tuple(week_start + timedelta(days=offset) for offset in range(7))
