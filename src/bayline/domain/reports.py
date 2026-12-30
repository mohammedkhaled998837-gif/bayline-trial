"""Reporting: turning stored facts into the numbers an operator acts on.

Every report is a pure function over already-loaded rows plus a thin service
that loads them, so the arithmetic can be tested without a database and the
queries stay set-based.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from bayline.domain.appointments import Appointment
from bayline.domain.carriers import Carrier
from bayline.domain.gate import Visit
from bayline.errors import validation_failure
from bayline.money import basis_points_of

MINUTES_PER_HOUR = 60


@dataclass(frozen=True, slots=True)
class DoorUtilization:
    """How much of one door's available time was actually booked."""

    door_id: str
    door_code: str
    appointments: int
    booked_minutes: int
    available_minutes: int

    @property
    def utilization_basis_points(self) -> int:
        """Booked time as hundredths of a percent of the window."""

        return basis_points_of(self.booked_minutes, self.available_minutes)


@dataclass(frozen=True, slots=True)
class OffHoursBooking:
    """A live booking that no longer fits the site's own calendar."""

    appointment_id: str
    carrier_code: str
    door_code: str | None
    window_start: datetime
    window_end: datetime
    reason: str


@dataclass(frozen=True, slots=True)
class CarrierDuplicate:
    """One contact detail two carrier accounts share."""

    field: str
    value: str
    carrier_codes: tuple[str, ...]
    carrier_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DoorIdle:
    """How many days one door sat with nothing booked on it."""

    door_id: str
    door_code: str
    days: int
    idle_days: int
    longest_idle_run: int
    booked_minutes: int

    @property
    def idle_basis_points(self) -> int:
        """Idle days as hundredths of a percent of the window's days."""

        return basis_points_of(self.idle_days, self.days)


@dataclass(frozen=True, slots=True)
class CarrierDwell:
    """Dwell behaviour for one carrier over a period."""

    carrier_id: str
    visits: int
    total_dwell_minutes: int
    longest_dwell_minutes: int
    open_visits: int

    @property
    def average_dwell_minutes(self) -> int:
        """Mean dwell, or zero when there is nothing to average."""

        if self.visits == 0:
            return 0
        return self.total_dwell_minutes // self.visits


def door_utilization(
    *,
    appointments: list[Appointment],
    door_codes: dict[str, str],
    window_minutes: int,
    exclude_statuses: tuple[str, ...] = ("cancelled", "no_show"),
) -> list[DoorUtilization]:
    """Booked minutes per door against the time the door was available."""

    if window_minutes <= 0:
        raise validation_failure("window_minutes", "must be positive")
    booked: dict[str, int] = dict.fromkeys(door_codes, 0)
    counted: dict[str, int] = dict.fromkeys(door_codes, 0)
    for appointment in appointments:
        if appointment.door_id is None or appointment.status in exclude_statuses:
            continue
        if appointment.door_id not in booked:
            continue
        booked[appointment.door_id] += appointment.window.minutes
        counted[appointment.door_id] += 1
    return [
        DoorUtilization(
            door_id=door_id,
            door_code=code,
            appointments=counted[door_id],
            booked_minutes=booked[door_id],
            available_minutes=window_minutes,
        )
        for door_id, code in sorted(door_codes.items(), key=lambda item: item[1])
    ]


def carrier_duplicates(*, carriers: list[Carrier]) -> list[CarrierDuplicate]:
    """Carrier accounts that share a contact email or an SCAC.

    Two accounts with one email or one SCAC are usually the same company entered
    twice, and the cost is quiet: the money splits across two statements and the
    detention on one account never meets the terms on the other. Blank details are
    not a collision, so they are skipped.
    """

    found: list[CarrierDuplicate] = []
    for field, attribute in (("email", "contact_email"), ("scac", "scac")):
        groups: dict[str, list[Carrier]] = {}
        for carrier in carriers:
            value = getattr(carrier, attribute)
            if value is None or not str(value).strip():
                continue
            groups.setdefault(str(value).strip().casefold(), []).append(carrier)
        for key in sorted(groups):
            shared = sorted(groups[key], key=lambda carrier: carrier.code)
            if len(shared) < 2:
                continue
            found.append(
                CarrierDuplicate(
                    field=field,
                    value=str(getattr(shared[0], attribute)),
                    carrier_codes=tuple(carrier.code for carrier in shared),
                    carrier_ids=tuple(carrier.id for carrier in shared),
                )
            )
    return found


def local_dates(*, start: datetime, end: datetime, zone: str) -> list[date]:
    """Every calendar day the window touches, in the site's own clock.

    A window that starts at eleven at night is one day of a door's life, not a sliver
    of two, and the days are counted where the operators are rather than in UTC.
    """

    local = ZoneInfo(zone)
    first = start.astimezone(local).date()
    last = end.astimezone(local).date()
    if end.astimezone(local).time() == time(0, 0) and last > first:
        last -= timedelta(days=1)
    if last < first:
        raise validation_failure("window", "ends before it starts")
    return [first + timedelta(days=day) for day in range((last - first).days + 1)]


def door_idle_days(
    *,
    appointments: list[Appointment],
    door_codes: dict[str, str],
    days: list[date],
    zone: str,
    exclude_statuses: tuple[str, ...] = ("cancelled", "no_show"),
) -> list[DoorIdle]:
    """Days with nothing booked, per door, with the longest stretch in one go.

    A door that took one booking in a month reads as busy in a total and as empty in
    this report, which is the question an operator asks before pricing a shift.
    """

    if not days:
        raise validation_failure("window", "must cover at least one day")
    local = ZoneInfo(zone)
    busy: dict[str, set[date]] = {door_id: set() for door_id in door_codes}
    booked: dict[str, int] = dict.fromkeys(door_codes, 0)
    for appointment in appointments:
        if appointment.door_id is None or appointment.status in exclude_statuses:
            continue
        if appointment.door_id not in busy:
            continue
        booked[appointment.door_id] += appointment.window.minutes
        first = appointment.window.start.astimezone(local).date()
        last = appointment.window.end.astimezone(local).date()
        for day in days:
            if first <= day <= last:
                busy[appointment.door_id].add(day)
    return [
        DoorIdle(
            door_id=door_id,
            door_code=code,
            days=len(days),
            idle_days=len(days) - len(busy[door_id]),
            longest_idle_run=_longest_run(days=days, busy=busy[door_id]),
            booked_minutes=booked[door_id],
        )
        for door_id, code in sorted(door_codes.items(), key=lambda item: item[1])
    ]


def _longest_run(*, days: list[date], busy: set[date]) -> int:
    """The longest stretch of consecutive days with nothing booked."""

    longest = 0
    current = 0
    for day in days:
        if day in busy:
            current = 0
            continue
        current += 1
        longest = max(longest, current)
    return longest


def carrier_dwell(*, visits: list[Visit], as_of: datetime) -> list[CarrierDwell]:
    """Average, total and longest dwell per carrier."""

    totals: dict[str, list[int]] = {}
    for visit in visits:
        dwell = visit.dwell_minutes(as_of=as_of)
        entry = totals.setdefault(visit.carrier_id, [0, 0, 0, 0])
        entry[0] += 1
        entry[1] += dwell
        entry[2] = max(entry[2], dwell)
        entry[3] += 1 if visit.is_open else 0
    return [
        CarrierDwell(
            carrier_id=carrier_id,
            visits=values[0],
            total_dwell_minutes=values[1],
            longest_dwell_minutes=values[2],
            open_visits=values[3],
        )
        for carrier_id, values in sorted(totals.items())
    ]
