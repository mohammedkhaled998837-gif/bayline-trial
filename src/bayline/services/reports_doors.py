"""Yard reports: how the doors were used and what the calendar no longer fits.

Booked minutes, the hour profile, dwell, the doors that sat empty, the bookings that
fell outside the calendar after it changed, and the carrier accounts that look like one
company entered twice. Each one reads rows the site already stores and does no
arithmetic of its own beyond counting.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bayline.clock import TimeWindow
from bayline.domain.appointments import Appointment
from bayline.domain.availability import open_windows
from bayline.domain.facilities import Facility
from bayline.domain.hours import covering_window
from bayline.domain.peak import HourLoad, hourly_load, local_days, weekday_load
from bayline.domain.reports import (
    CarrierDuplicate,
    CarrierDwell,
    DoorIdle,
    DoorUtilization,
    OffHoursBooking,
    carrier_duplicates,
    carrier_dwell,
    door_idle_days,
    door_utilization,
    local_dates,
)
from bayline.domain.reports_exposure import (
    dwell_months,
)
from bayline.errors import validation_failure
from bayline.services.closures import closed_days
from bayline.services.gate import visits_in_window
from bayline.store import repositories
from bayline.store.db import Database


def door_utilization_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[DoorUtilization]:
    """Booked minutes per door for a window at one facility."""

    doors = repositories.doors.list_for_facility(database, facility_id)
    appointments = repositories.appointments.list_for_facility(database, facility_id, start, end)
    window_minutes = max(1, int((end - start).total_seconds() // 60))
    return door_utilization(
        appointments=appointments,
        door_codes={door.id: door.code for door in doors},
        window_minutes=window_minutes,
    )


def door_idle_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[DoorIdle]:
    """Days with nothing booked, per door, for a window at one facility."""

    facility = repositories.facilities.get(database, facility_id)
    doors = repositories.doors.list_for_facility(database, facility_id)
    days = local_dates(start=start, end=end, zone=facility.timezone)
    return door_idle_days(
        appointments=repositories.appointments.list_for_facility(database, facility_id, start, end),
        door_codes={door.id: door.code for door in doors},
        days=days,
        zone=facility.timezone,
    )


def dormant_doors_report(
    database: Database, facility_id: str, *, as_of: datetime, days: int = 30
) -> list[DoorIdle]:
    """Doors that took no booking at all in the last ``days`` days.

    The idle report counts empty days for every door; this keeps only the ones with
    nothing booked in the whole window, which is the list a site asks for before it
    closes a position or reopens one.
    """

    if days <= 0:
        raise validation_failure("days", "must be positive")
    rows = door_idle_report(database, facility_id, start=as_of - timedelta(days=days), end=as_of)
    return [row for row in rows if row.idle_days == row.days]


def off_hours_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[OffHoursBooking]:
    """Live bookings that fall on a closed day or outside the site's opening hours.

    A booking is checked against the calendar when it is made. This asks the same
    question later, because hours and closed days change after a booking exists, and a
    truck that arrives to a shut gate is the cost of not asking.
    """

    facility = repositories.facilities.get(database, facility_id)
    windows = tuple(repositories.hours.list_for_facility(database, facility_id))
    codes = {carrier.id: carrier.code for carrier in repositories.carriers.list_all(database)}
    doors = {
        door.id: door.code for door in repositories.doors.list_for_facility(database, facility_id)
    }
    rows: list[OffHoursBooking] = []
    bookings = repositories.appointments.list_for_facility(database, facility_id, start, end)
    for appointment in bookings:
        if not appointment.is_live:
            continue
        day = appointment.window_start.astimezone(ZoneInfo(facility.timezone)).date()
        closure = repositories.closures.find_day(database, facility_id, day)
        if closure is not None:
            rows.append(_off_hours(appointment, codes, doors, f"site closed on {day.isoformat()}"))
            continue
        if (
            windows
            and covering_window(
                windows, appointment.window_start, appointment.window_end, facility.timezone
            )
            is None
        ):
            rows.append(_off_hours(appointment, codes, doors, "outside the site's hours"))
    rows.sort(key=lambda row: (row.window_start, row.appointment_id))
    return rows


def _off_hours(
    appointment: Appointment, codes: dict[str, str], doors: dict[str, str], reason: str
) -> OffHoursBooking:
    """One booking as the off-hours report prints it."""

    return OffHoursBooking(
        appointment_id=appointment.id,
        carrier_code=codes.get(appointment.carrier_id, appointment.carrier_id),
        door_code=None if appointment.door_id is None else doors.get(appointment.door_id),
        window_start=appointment.window_start,
        window_end=appointment.window_end,
        reason=reason,
    )


def duplicate_carriers_report(database: Database) -> list[CarrierDuplicate]:
    """Carrier accounts that share a contact email or an SCAC."""

    return carrier_duplicates(carriers=repositories.carriers.list_all(database))


def peak_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[HourLoad]:
    """Booked minutes against open door-minutes, hour by hour in the site's clock."""

    facility, openings, bookings = _load_inputs(database, facility_id, start, end)
    return list(
        hourly_load(
            openings=openings,
            door_count=_active_doors(database, facility_id),
            bookings=bookings,
            zone=facility.timezone,
        )
    )


def weekday_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[tuple[int, HourLoad]]:
    """The same booked-against-open minutes, split by weekday."""

    facility, openings, bookings = _load_inputs(database, facility_id, start, end)
    return list(
        weekday_load(
            openings=openings,
            door_count=_active_doors(database, facility_id),
            bookings=bookings,
            zone=facility.timezone,
        )
    )


def _active_doors(database: Database, facility_id: str) -> int:
    """How many doors a site could put a trailer on."""

    return len(repositories.doors.list_active(database, facility_id))


def _load_inputs(
    database: Database, facility_id: str, start: datetime, end: datetime
) -> tuple[Facility, dict[date, tuple[TimeWindow, ...]], list[TimeWindow]]:
    """The site, its real opening windows per day and the bookings to price."""

    facility = repositories.facilities.get(database, facility_id)
    days = local_days(start, end, facility.timezone)
    closed = closed_days(database, facility_id, days)
    hours = repositories.hours.list_for_facility(database, facility_id)
    appointments = repositories.appointments.list_for_facility(database, facility_id, start, end)
    return (
        facility,
        {day: open_windows(hours, day, facility.timezone, closed=closed) for day in days},
        [appointment.window for appointment in appointments if appointment.is_live],
    )


def dwell_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CarrierDwell]:
    """Dwell statistics per carrier for a window at one facility.

    ``carrier_id`` narrows the report to one account, so every per-carrier report
    answers the same flag the same way.
    """

    visits = [
        visit
        for visit in visits_in_window(database, facility_id, start=start, end=end)
        if carrier_id is None or visit.carrier_id == carrier_id
    ]
    return carrier_dwell(visits=visits, as_of=end)


def dwell_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[tuple[date, CarrierDwell]]:
    """Dwell per carrier per month, from the visits the window reads."""

    facility = repositories.facilities.get(database, facility_id)
    visits = [
        visit
        for visit in visits_in_window(database, facility_id, start=start, end=end)
        if carrier_id is None or visit.carrier_id == carrier_id
    ]
    return dwell_months(visits=visits, as_of=end, zone=facility.timezone)
