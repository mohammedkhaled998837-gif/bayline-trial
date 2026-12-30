"""The dwell exports: how long trailers stayed, per carrier, and what is still on site.

Dwell is the number a site negotiates with: a carrier that keeps a trailer for six hours costs
a dock a booking. Both files read the same rows the tables print, so the spreadsheet a site
sends a carrier cannot disagree with the screen it read them off.
"""

from __future__ import annotations

from datetime import date

from bayline.domain.exchange import write_csv
from bayline.domain.reports import (
    CarrierDwell,
    DoorIdle,
)
from bayline.domain.reports_exposure import (
    ExposureByCarrier,
    ExposureRow,
)

DWELL_HEADERS = (
    "carrier_id",
    "visits",
    "average_dwell_minutes",
    "longest_dwell_minutes",
    "open_visits",
)

OVERSTAY_HEADERS = (
    "trailer_number",
    "carrier_id",
    "arrival_at",
    "dwell_minutes",
    "free_minutes",
    "minutes_over_free",
    "accrued_cents",
)

IDLE_HEADERS = (
    "door_code",
    "days",
    "idle_days",
    "longest_idle_run",
    "booked_minutes",
)

EXPOSURE_HEADERS = (
    "trailer_number",
    "carrier_id",
    "arrival_at",
    "dwell_minutes",
    "billable_minutes",
    "accrued_cents",
)

EXPOSURE_BY_CARRIER_HEADERS = (
    "carrier_id",
    "trailers",
    "billable_minutes",
    "accrued_cents",
    "oldest_dwell_minutes",
)


def export_dwell(rows: list[CarrierDwell]) -> str:
    """Dwell per carrier as CSV, from the rows the table prints."""

    return write_csv(
        DWELL_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "visits": row.visits,
                "average_dwell_minutes": row.average_dwell_minutes,
                "longest_dwell_minutes": row.longest_dwell_minutes,
                "open_visits": row.open_visits,
            }
            for row in rows
        ],
    )


def export_overstay(rows: list[ExposureRow]) -> str:
    """Trailers already past their free time, as CSV, one row per trailer."""

    return write_csv(
        OVERSTAY_HEADERS,
        [
            {
                "trailer_number": row.trailer_number,
                "carrier_id": row.carrier_id,
                "arrival_at": row.arrival_at.isoformat(),
                "dwell_minutes": row.dwell_minutes,
                "free_minutes": row.free_minutes,
                "minutes_over_free": row.minutes_over_free,
                "accrued_cents": row.accrued_cents,
            }
            for row in rows
        ],
    )


def export_idle(rows: list[DoorIdle]) -> str:
    """Empty days per door, as CSV, one row per door."""

    return write_csv(
        IDLE_HEADERS,
        [
            {
                "door_code": row.door_code,
                "days": row.days,
                "idle_days": row.idle_days,
                "longest_idle_run": row.longest_idle_run,
                "booked_minutes": row.booked_minutes,
            }
            for row in rows
        ],
    )


def export_exposure(rows: list[ExposureRow]) -> str:
    """Detention accruing on the trailers still on site, as CSV, one row per trailer."""

    return write_csv(
        EXPOSURE_HEADERS,
        [
            {
                "trailer_number": row.trailer_number,
                "carrier_id": row.carrier_id,
                "arrival_at": row.arrival_at.isoformat(),
                "dwell_minutes": row.dwell_minutes,
                "billable_minutes": row.billable_minutes,
                "accrued_cents": row.accrued_cents,
            }
            for row in rows
        ],
    )


def export_exposure_by_carrier(rows: list[ExposureByCarrier]) -> str:
    """What each carrier's trailers are accruing, as CSV, from the rolled-up rows."""

    return write_csv(
        EXPOSURE_BY_CARRIER_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "trailers": row.trailers,
                "billable_minutes": row.billable_minutes,
                "accrued_cents": row.accrued_cents,
                "oldest_dwell_minutes": row.oldest_dwell_minutes,
            }
            for row in rows
        ],
    )


def export_dwell_months(rows: list[tuple[date, CarrierDwell]]) -> str:
    """Dwell month by month as CSV, with the month each row was counted in."""

    return write_csv(
        ("month_start", *DWELL_HEADERS),
        [
            {
                "month_start": month.isoformat(),
                "carrier_id": row.carrier_id,
                "visits": row.visits,
                "average_dwell_minutes": row.average_dwell_minutes,
                "longest_dwell_minutes": row.longest_dwell_minutes,
                "open_visits": row.open_visits,
            }
            for month, row in rows
        ],
    )
