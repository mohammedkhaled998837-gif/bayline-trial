"""Dock appointments: booking a trailer into a door at a point in time.

An appointment is a half-open window ``[start, end)`` on one door for one
carrier. The rules that make the schedule trustworthy are:

* a door can hold at most one live appointment in any instant;
* a carrier cannot be in two places at the same facility at once;
* only certain kinds of visit fit certain kinds of door;
* the status only moves along the documented transitions.

The domain owns those rules so the CLI, the importer and any future surface all
answer the same way.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from bayline.clock import TimeWindow
from bayline.domain.doors import MAX_TRAILER_FT, MIN_TRAILER_FT
from bayline.domain.validation import require_choice, require_int
from bayline.errors import TransitionError, validation_failure

APPOINTMENT_KINDS = ("drop", "live", "pickup")
APPOINTMENT_STATUSES = (
    "requested",
    "confirmed",
    "checked_in",
    "at_door",
    "completed",
    "cancelled",
    "no_show",
)
LIVE_STATUSES = ("requested", "confirmed", "checked_in", "at_door")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("confirmed", "cancelled"),
    "confirmed": ("checked_in", "cancelled", "no_show"),
    "checked_in": ("at_door", "cancelled"),
    "at_door": ("completed",),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
MIN_WINDOW_MINUTES = 15
MAX_WINDOW_MINUTES = 8 * 60
DOOR_KINDS_BY_VISIT: dict[str, tuple[str, ...]] = {
    "drop": ("dock", "yard"),
    "live": ("dock",),
    "pickup": ("dock",),
}


@dataclass(frozen=True, slots=True)
class Appointment:
    """One booked visit window."""

    id: str
    facility_id: str
    door_id: str | None
    carrier_id: str
    shipment_id: str | None
    kind: str
    window_start: datetime
    window_end: datetime
    status: str
    created_at: datetime
    updated_at: datetime

    @property
    def window(self) -> TimeWindow:
        """The booked window as an interval."""

        return TimeWindow(start=self.window_start, end=self.window_end)

    @property
    def is_live(self) -> bool:
        """Report whether the booking still holds its door."""

        return self.status in LIVE_STATUSES


@dataclass(frozen=True, slots=True)
class AppointmentDraft:
    """Validated values for an appointment that does not exist yet."""

    facility_id: str
    door_id: str | None
    carrier_id: str
    shipment_id: str | None
    kind: str
    window: TimeWindow
    # The trailer's length, when the operator knows it. A door carries the longest trailer it
    # takes, so a booking that names a length can be refused against it; a booking that leaves
    # it out says the limit was not checked rather than pretending the trailer fits.
    trailer_length_ft: int | None = None


def draft_appointment(
    *,
    facility_id: str,
    door_id: str | None,
    carrier_id: str,
    shipment_id: str | None,
    kind: object,
    window_start: datetime,
    window_end: datetime,
    trailer_length_ft: object = None,
) -> AppointmentDraft:
    """Validate the shape of a booking before any conflict check runs."""

    if window_start.tzinfo is None or window_end.tzinfo is None:
        raise validation_failure("window", "both ends must carry a UTC offset")
    if window_end <= window_start:
        raise validation_failure("window", "end must be after start")
    length = int((window_end - window_start).total_seconds() // 60)
    if length < MIN_WINDOW_MINUTES:
        raise validation_failure("window", f"must be at least {MIN_WINDOW_MINUTES} minutes")
    if length > MAX_WINDOW_MINUTES:
        raise validation_failure("window", f"must be at most {MAX_WINDOW_MINUTES} minutes")
    return AppointmentDraft(
        facility_id=facility_id,
        door_id=door_id,
        carrier_id=carrier_id,
        shipment_id=shipment_id,
        kind=require_choice(kind, "kind", APPOINTMENT_KINDS),
        window=TimeWindow(start=window_start, end=window_end),
        trailer_length_ft=_trailer_length(trailer_length_ft),
    )


def _trailer_length(length: object) -> int | None:
    """The trailer's length in feet, when the booking names one."""

    if length is None:
        return None
    return require_int(length, "trailer_length_ft", minimum=MIN_TRAILER_FT, maximum=MAX_TRAILER_FT)


def door_fits(kind: str, door_kind: str) -> bool:
    """Report whether a visit kind may be scheduled on a door kind."""

    return door_kind in DOOR_KINDS_BY_VISIT.get(kind, ())


def can_transition(status: str, target: str) -> bool:
    """Report whether the state machine allows ``status -> target``."""

    return target in TRANSITIONS.get(status, ())


def transition(appointment: Appointment, target: str, *, moment: datetime) -> Appointment:
    """Move an appointment to ``target`` or refuse with the allowed targets named."""

    if not can_transition(appointment.status, target):
        allowed = TRANSITIONS.get(appointment.status, ())
        expected = ", ".join(allowed) if allowed else "nothing (the status is final)"
        raise TransitionError(
            f"appointment {appointment.id} is {appointment.status} and can move to {expected}, "
            f"not {target}",
        )
    return replace(appointment, status=target, updated_at=moment)


def overlapping_doors(candidate: Appointment, others: list[Appointment]) -> list[Appointment]:
    """Every live appointment that would collide with ``candidate`` on its door."""

    if candidate.door_id is None:
        return []
    return [
        other
        for other in others
        if other.is_live
        and other.id != candidate.id
        and other.door_id == candidate.door_id
        and other.window.overlaps(candidate.window)
    ]


def overlapping_carrier_bookings(
    candidate: Appointment, others: list[Appointment]
) -> list[Appointment]:
    """Every live booking that would put the same carrier in two places at once."""

    return [
        other
        for other in others
        if other.is_live
        and other.id != candidate.id
        and other.carrier_id == candidate.carrier_id
        and other.facility_id == candidate.facility_id
        and other.window.overlaps(candidate.window)
    ]


def shifted(appointment: Appointment, *, start: datetime) -> Appointment:
    """Return a copy moved to a new start, keeping its length."""

    length = timedelta(minutes=appointment.window.minutes)
    return replace(appointment, window_start=start, window_end=start + length)
