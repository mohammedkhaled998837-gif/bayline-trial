"""Which stays used up their free time, read from the visits that have already finished.

The window comes from the contract that covered each arrival, resolved the same way the
exposure page resolves it, so a stay that was inside its free time yesterday is not billed
tomorrow. Only finished stays are counted: an open one has not finished spending its window.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.reports_free_time import (
    CarrierFreeTime,
    FreeTimeMonth,
    FreeTimeVisit,
    free_time_by_carrier,
    free_time_months,
)
from bayline.services.gate import visits_in_window
from bayline.store import repositories
from bayline.store.db import Database


def free_time_visits(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[FreeTimeVisit]:
    """Every stay that finished inside ``[start, end)``, with the window it was allowed.

    A stay with no contract behind it is kept with a window of zero rather than dropped: the
    site still parked the trailer, and hiding it would make the report disagree with the yard.
    """

    rows: list[FreeTimeVisit] = []
    for visit in visits_in_window(database, facility_id, start=start, end=end):
        if visit.departure_at is None:
            continue
        if carrier_id is not None and visit.carrier_id != carrier_id:
            continue
        contract = repositories.contracts.find_covering(
            database, facility_id, visit.carrier_id, visit.arrival_at
        )
        rows.append(
            FreeTimeVisit(
                trailer_number=visit.trailer_number,
                carrier_id=visit.carrier_id,
                arrival_at=visit.arrival_at,
                dwell_minutes=visit.dwell_minutes(as_of=visit.departure_at),
                free_minutes=0 if contract is None else contract.free_minutes,
            )
        )
    return sorted(rows, key=lambda row: (row.arrival_at, row.trailer_number))


def free_time_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CarrierFreeTime]:
    """The free time given and used per carrier, from the finished stays behind it."""

    return free_time_by_carrier(
        free_time_visits(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    )


def free_time_csv(rows: list[CarrierFreeTime]) -> str:
    """The carrier figures as CSV, one row each, in the order the table prints them."""

    lines = [
        "carrier_id,visits,overstayed_visits,overstayed_share,dwell_minutes,free_minutes,"
        "minutes_over_free"
    ]
    for row in rows:
        lines.append(
            ",".join(
                (
                    row.carrier_id,
                    str(row.visits),
                    str(row.overstayed_visits),
                    f"{row.overstayed_share:.3f}",
                    str(row.dwell_minutes),
                    str(row.free_minutes),
                    str(row.minutes_over_free),
                )
            )
        )
    return "\n".join(lines) + "\n"


def free_time_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[FreeTimeMonth]:
    """The same finished stays as ``free_time_report``, cut by the month they arrived in."""

    facility = repositories.facilities.get(database, facility_id)
    rows = free_time_visits(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    return free_time_months(rows, zone=facility.timezone)
