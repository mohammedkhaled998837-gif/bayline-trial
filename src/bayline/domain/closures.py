"""Days a site is shut.

Weekly hours answer "when is this site normally open". A closure answers the
other half: the public holiday, the stocktake, the day the yard is resurfaced.
A booking on a closed day is refused for the same reason a booking at midnight
is, and the slot search stops offering it, so the two answers cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bayline.domain.validation import optional_text
from bayline.errors import validation_failure

MAX_REASON_LENGTH = 120
MAX_CLOSURE_DAYS = 60


@dataclass(frozen=True, slots=True)
class Closure:
    """One day a facility is shut."""

    id: str
    facility_id: str
    day: date
    reason: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ClosureDraft:
    """Validated values for a closure that does not exist yet."""

    facility_id: str
    day: date
    reason: str | None


def parse_day(value: object, field: str = "day") -> date:
    """A calendar day from an operator's argument or a stored row."""

    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise validation_failure(field, "must be a date, YYYY-MM-DD")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise validation_failure(field, "must be a date, YYYY-MM-DD") from exc


def draft_closure(*, facility_id: str, day: object, reason: object = None) -> ClosureDraft:
    """Validate operator input for a closure."""

    return ClosureDraft(
        facility_id=facility_id,
        day=parse_day(day),
        reason=optional_text(reason, "reason", max_length=MAX_REASON_LENGTH),
    )


def draft_closure_range(
    *, facility_id: str, first_day: object, last_day: object, reason: object = None
) -> tuple[ClosureDraft, ...]:
    """Every day a closure covers, refusing a range that runs backwards.

    A holiday is usually a week, not a day, so the range is the normal case and
    a single day is the short version of it. The span is capped because a
    closure of a year is a mistake in the argument, not a plan.
    """

    first = parse_day(first_day, "date")
    last = parse_day(last_day, "to")
    if last < first:
        raise validation_failure("to", "must not be before the start date")
    span = (last - first).days + 1
    if span > MAX_CLOSURE_DAYS:
        raise validation_failure("to", f"at most {MAX_CLOSURE_DAYS} days")
    return tuple(
        draft_closure(facility_id=facility_id, day=first + timedelta(days=offset), reason=reason)
        for offset in range(span)
    )


def describe(closure: Closure) -> str:
    """The day as an operator reads it, with the reason when one was given."""

    day = closure.day.isoformat()
    return day if closure.reason is None else f"{day} ({closure.reason})"
