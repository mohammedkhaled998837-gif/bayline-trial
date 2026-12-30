"""The door exports: how full the dock was, door by door and hour by hour.

The utilization and peak reports answer the question a site argues about at a staffing
meeting, so both can leave as a spreadsheet. They are kept together and apart from the
other exports because they read the same two things - the doors and the bookings - and a
change to how a booked minute is counted has to move both files at once.
"""

from __future__ import annotations

from bayline.domain.exchange import write_csv
from bayline.domain.hours import WEEKDAY_NAMES
from bayline.domain.peak import HourLoad
from bayline.domain.reports import (
    DoorUtilization,
    OffHoursBooking,
)

UTILIZATION_HEADERS = (
    "door_code",
    "appointments",
    "booked_minutes",
    "available_minutes",
    "use_percent",
)

PEAK_HEADERS = (
    "hour",
    "open_minutes",
    "booked_minutes",
    "use_percent",
)

PEAK_WEEKDAY_HEADERS = (
    "weekday",
    "day",
    "hour",
    "open_minutes",
    "booked_minutes",
    "use_percent",
)


def percent_text(basis_points: int) -> str:
    """Hundredths of a percent as a spreadsheet can subtract, e.g. ``62.50``."""

    return f"{basis_points / 100:.2f}"


OFF_HOURS_HEADERS = (
    "appointment_id",
    "carrier_code",
    "door_code",
    "window_start",
    "window_end",
    "reason",
)


def export_utilization(rows: list[DoorUtilization]) -> str:
    """Booked time per door as CSV, from the rows the table prints."""

    return write_csv(
        UTILIZATION_HEADERS,
        [
            {
                "door_code": row.door_code,
                "appointments": row.appointments,
                "booked_minutes": row.booked_minutes,
                "available_minutes": row.available_minutes,
                "use_percent": percent_text(row.utilization_basis_points),
            }
            for row in rows
        ],
    )


def export_off_hours(rows: list[OffHoursBooking]) -> str:
    """Bookings that no longer fit the site calendar, as CSV, one row per booking."""

    return write_csv(
        OFF_HOURS_HEADERS,
        [
            {
                "appointment_id": row.appointment_id,
                "carrier_code": row.carrier_code,
                "door_code": row.door_code or "",
                "window_start": row.window_start.isoformat(),
                "window_end": row.window_end.isoformat(),
                "reason": row.reason,
            }
            for row in rows
        ],
    )


def export_peak(rows: list[HourLoad]) -> str:
    """The hour-by-hour load profile as CSV, from the rows the table prints."""

    return write_csv(
        PEAK_HEADERS,
        [
            {
                "hour": row.hour,
                "open_minutes": row.open_minutes,
                "booked_minutes": row.booked_minutes,
                "use_percent": row.use_percent,
            }
            for row in rows
        ],
    )


def export_peak_weekdays(rows: list[tuple[int, HourLoad]]) -> str:
    """The weekday-by-hour load profile as CSV, one row per day and hour."""

    return write_csv(
        PEAK_WEEKDAY_HEADERS,
        [
            {
                "weekday": weekday,
                "day": WEEKDAY_NAMES[weekday],
                "hour": load.hour,
                "open_minutes": load.open_minutes,
                "booked_minutes": load.booked_minutes,
                "use_percent": load.use_percent,
            }
            for weekday, load in rows
        ],
    )
