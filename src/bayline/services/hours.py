"""Operating-hours use cases."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bayline.domain.facilities import Facility
from bayline.domain.hours import DailyWindow, covering_window, validate_windows
from bayline.errors import ConflictError
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database

MAX_HOURS_LOOKAHEAD_DAYS = 180


def set_operating_hours(
    database: Database,
    facility_id: str,
    *,
    windows: tuple[DailyWindow, ...],
    actor: object,
    moment: datetime | None = None,
) -> tuple[DailyWindow, ...]:
    """Replace a facility's opening hours, refusing two windows on one weekday."""

    validate_windows(windows)
    occurred_at = moment or utc_now()
    with database.transaction():
        facility = repositories.facilities.get(database, facility_id)
        _refuse_while_booked(database, facility, windows, occurred_at)
        repositories.hours.replace_all(database, facility_id, windows)
        record_audit(
            database,
            actor=actor,
            action="facility.hours",
            entity_type="facility",
            entity_id=facility.id,
            detail={
                "timezone": facility.timezone,
                "windows": [
                    {"weekday": window.weekday, "hours": window.label} for window in windows
                ],
            },
            occurred_at=occurred_at,
        )
    return windows


def _refuse_while_booked(
    database: Database, facility: Facility, windows: tuple[DailyWindow, ...], moment: datetime
) -> None:
    """New hours that leave a live booking outside them are refused.

    The booking was inside the hours when it was made, and moving the hours afterwards
    turns it into a truck at a shut gate. The bookings are named, so they are moved first
    and the hours change second. Days already past are not asked about.
    """

    if not windows:
        return
    horizon = moment + timedelta(days=MAX_HOURS_LOOKAHEAD_DAYS)
    stranded = [
        appointment
        for appointment in repositories.appointments.list_for_facility(
            database, facility.id, moment, horizon
        )
        if appointment.is_live
        and covering_window(
            windows, appointment.window_start, appointment.window_end, facility.timezone
        )
        is None
    ]
    if not stranded:
        return
    first = stranded[0]
    raise ConflictError(
        f"facility {facility.code} has {len(stranded)} live booking(s) outside the new hours, "
        f"the first opening {first.window_start.isoformat()}; "
        "move them before changing the hours",
    )


def operating_hours(database: Database, facility_id: str) -> tuple[DailyWindow, ...]:
    """The configured opening hours of one facility."""

    repositories.facilities.get(database, facility_id)
    return repositories.hours.list_for_facility(database, facility_id)


def require_open(database: Database, facility_id: str, *, start: datetime, end: datetime) -> None:
    """Refuse a booking outside the facility's hours when hours are configured."""

    facility = repositories.facilities.get(database, facility_id)
    day = start.astimezone(ZoneInfo(facility.timezone)).date()
    closure = repositories.closures.find_day(database, facility_id, day)
    if closure is not None:
        reason = "" if closure.reason is None else f" ({closure.reason})"
        raise ConflictError(
            f"facility {facility.code} is closed on {closure.day.isoformat()}{reason}"
        )
    windows = repositories.hours.list_for_facility(database, facility_id)
    if not windows:
        return
    if covering_window(windows, start, end, facility.timezone) is None:
        open_days = ", ".join(f"{window.weekday} {window.label}" for window in windows)
        raise ConflictError(
            f"facility {facility.code} is open {open_days} ({facility.timezone}); "
            "the requested window falls outside those hours",
        )
