"""Availability use cases: which windows a facility could still take.

The search reads the same three sources the booking path checks: opening hours,
door kind fit and the live schedule. It never writes, so a dispatcher can ask
it as often as they like.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from bayline.clock import TimeWindow
from bayline.domain.appointments import door_fits
from bayline.domain.availability import (
    DEFAULT_SEARCH_DAYS,
    DEFAULT_STEP_MINUTES,
    MAX_RESULTS,
    MAX_SEARCH_DAYS,
    Slot,
    day_bounds,
    free_slots,
    merge_runs,
    open_windows,
)
from bayline.domain.doors import Door
from bayline.errors import ConflictError, validation_failure
from bayline.services.clock import utc_now
from bayline.services.closures import closed_days
from bayline.store import repositories
from bayline.store.db import Database


def find_slots(
    database: Database,
    facility_id: str,
    *,
    day: date,
    duration_minutes: int,
    kind: str | None = None,
    door_id: str | None = None,
    step_minutes: int = DEFAULT_STEP_MINUTES,
    as_of: datetime | None = None,
    merge: bool = False,
) -> list[Slot]:
    """Every start on ``day`` that fits ``duration_minutes`` on an eligible door."""

    facility = repositories.facilities.get(database, facility_id)
    openings = open_windows(
        repositories.hours.list_for_facility(database, facility_id),
        day,
        facility.timezone,
        closed=closed_days(database, facility_id, (day,)),
    )
    doors = _candidate_doors(database, facility_id, kind=kind, door_id=door_id)
    if not doors:
        return []
    bounds = day_bounds(day, facility.timezone)
    booked = repositories.appointments.list_for_facility(
        database, facility_id, bounds.start, bounds.end
    )
    busy: dict[str, list[TimeWindow]] = {door.id: [] for door in doors}
    for appointment in booked:
        if appointment.is_live and appointment.door_id in busy:
            busy[appointment.door_id].append(appointment.window)
    slots = free_slots(
        openings,
        duration_minutes=duration_minutes,
        step_minutes=step_minutes,
        busy=busy,
        not_before=as_of or utc_now(),
    )
    return merge_runs(slots) if merge else slots


def find_next_slots(
    database: Database,
    facility_id: str,
    *,
    first_day: date,
    duration_minutes: int,
    count: int = 1,
    within_days: int = DEFAULT_SEARCH_DAYS,
    kind: str | None = None,
    door_id: str | None = None,
    step_minutes: int = DEFAULT_STEP_MINUTES,
    as_of: datetime | None = None,
) -> list[tuple[date, Slot]]:
    """The soonest ``count`` windows that fit, searching forward from ``first_day``.

    A dispatcher asking "when can I take this trailer?" wants a shortlist, not a
    single day. The search walks the calendar one local day at a time and stops
    as soon as it has enough starts, so a busy Monday does not cost a read of the
    whole month, and a quiet week does not hide the first window that fits.
    """

    if count < 1:
        raise validation_failure("count", "at least one window")
    if count > MAX_RESULTS:
        raise validation_failure("count", f"at most {MAX_RESULTS} windows")
    if not 1 <= within_days <= MAX_SEARCH_DAYS:
        raise validation_failure("within_days", f"between 1 and {MAX_SEARCH_DAYS} days")
    found: list[tuple[date, Slot]] = []
    for offset in range(within_days):
        day = first_day + timedelta(days=offset)
        for slot in find_slots(
            database,
            facility_id,
            day=day,
            duration_minutes=duration_minutes,
            kind=kind,
            door_id=door_id,
            step_minutes=step_minutes,
            as_of=as_of,
        ):
            found.append((day, slot))
            if len(found) >= count:
                return found
    return found


def _candidate_doors(
    database: Database, facility_id: str, *, kind: str | None, door_id: str | None
) -> list[Door]:
    if door_id is not None:
        door = repositories.doors.get(database, door_id)
        if door.facility_id != facility_id:
            raise ConflictError(f"door {door.code} belongs to a different facility")
        if door.status != "active":
            raise ConflictError(f"door {door.code} is out of service")
        doors = [door]
    else:
        doors = repositories.doors.list_active(database, facility_id)
    if kind is None:
        return doors
    return [door for door in doors if door_fits(kind, door.kind)]
