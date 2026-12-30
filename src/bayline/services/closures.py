"""Closure use cases: shutting a site for a day, and opening it again."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from bayline.domain.closures import Closure, draft_closure_range
from bayline.domain.facilities import Facility
from bayline.errors import ConflictError
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def _refuse_while_booked(database: Database, facility: Facility, day: date) -> None:
    """A day that still has trailers booked on it cannot be shut.

    Closing over a live booking leaves a carrier with a window nobody will keep and a
    truck at a locked gate. The bookings are named, so the day is shut after they are
    moved or cancelled rather than before.
    """

    local = ZoneInfo(facility.timezone)
    start = datetime.combine(day, time(0, 0), tzinfo=local).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    booked = [
        appointment
        for appointment in repositories.appointments.list_for_facility(
            database, facility.id, start, end
        )
        if appointment.is_live
    ]
    if not booked:
        return
    raise ConflictError(
        f"facility {facility.code} has {len(booked)} live booking(s) on {day.isoformat()}, "
        f"the first opening {booked[0].window_start.isoformat()}; "
        "move or cancel them before closing the day",
    )


def close_days(
    database: Database,
    facility_id: str,
    *,
    day: object,
    last_day: object | None = None,
    reason: object = None,
    actor: object,
    moment: datetime | None = None,
) -> list[Closure]:
    """Shut a facility for a day or a run of days, all of it or none of it.

    A range that touches a day already closed is refused as a whole, naming the
    day. Half a holiday is worse than none: the site would look open on a day
    the operator believes it shut.
    """

    drafts = draft_closure_range(
        facility_id=facility_id,
        first_day=day,
        last_day=day if last_day is None else last_day,
        reason=reason,
    )
    occurred_at = moment or utc_now()
    with database.transaction():
        facility = repositories.facilities.get(database, facility_id)
        for draft in drafts:
            if repositories.closures.find_day(database, facility_id, draft.day) is not None:
                raise ConflictError(
                    f"facility {facility.code} is already closed on {draft.day.isoformat()}"
                )
            _refuse_while_booked(database, facility, draft.day)
        closed = [
            repositories.closures.insert(database, draft, moment=occurred_at) for draft in drafts
        ]
        record_audit(
            database,
            actor=actor,
            action="facility.closure",
            entity_type="facility",
            entity_id=facility.id,
            detail={
                "days": [closure.day.isoformat() for closure in closed],
                "reason": closed[0].reason,
            },
            occurred_at=occurred_at,
        )
    return closed


def reopen_day(
    database: Database, closure_id: str, *, actor: object, moment: datetime | None = None
) -> Closure:
    """Open a closed day again, keeping the change in the audit trail."""

    occurred_at = moment or utc_now()
    with database.transaction():
        closure = repositories.closures.get(database, closure_id)
        repositories.closures.delete(database, closure_id)
        record_audit(
            database,
            actor=actor,
            action="facility.reopen",
            entity_type="facility",
            entity_id=closure.facility_id,
            detail={"day": closure.day.isoformat(), "closure_id": closure.id},
            occurred_at=occurred_at,
        )
    return closure


def list_closures(
    database: Database, facility_id: str, *, start: date | None = None, end: date | None = None
) -> list[Closure]:
    """Every closed day at one facility, oldest first."""

    repositories.facilities.get(database, facility_id)
    return repositories.closures.list_for_facility(database, facility_id, start=start, end=end)


def closed_days(database: Database, facility_id: str, days: Iterable[date]) -> set[date]:
    """Which of ``days`` the facility is shut on, read in one query."""

    wanted = set(days)
    if not wanted:
        return set()
    found = repositories.closures.list_for_facility(
        database, facility_id, start=min(wanted), end=max(wanted)
    )
    return {closure.day for closure in found if closure.day in wanted}


def closure_on(database: Database, facility_id: str, day: date) -> Closure | None:
    """The closure covering one day, if the site is shut then."""

    return repositories.closures.find_day(database, facility_id, day)
