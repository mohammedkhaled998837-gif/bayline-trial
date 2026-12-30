"""Which debts a site gave up on in a period, and what they cost.

The rows come from one repository read and are cut by the domain functions, so the per-carrier
table and the total are two readings of the same list.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.reports_write_offs import (
    CarrierWriteOffs,
    WriteOffMonth,
    write_off_months,
    write_offs_between,
    write_offs_by_carrier,
)
from bayline.domain.write_offs import WriteOff
from bayline.store import repositories
from bayline.store.db import Database


def write_off_rows(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[WriteOff]:
    """Every write-off at a site dated inside the window that still stands, oldest first.

    A write-off the site took back is left out: the debt came alive again, so the month did
    not lose that money after all. The row itself stays in the table, which is where the
    decision is kept.
    """

    return write_offs_between(
        [
            row
            for row in repositories.write_offs.list_for_facility(database, facility_id)
            if row.reversed_at is None and (carrier_id is None or row.carrier_id == carrier_id)
        ],
        start=start,
        end=end,
    )


def write_off_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CarrierWriteOffs]:
    """The written-off money per carrier for the window."""

    return write_offs_by_carrier(
        write_off_rows(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    )


def write_off_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[WriteOffMonth]:
    """The same write-offs as ``write_off_report``, cut by the month they were written in."""

    facility = repositories.facilities.get(database, facility_id)
    return write_off_months(
        write_off_rows(database, facility_id, start=start, end=end, carrier_id=carrier_id),
        zone=facility.timezone,
    )


def write_offs_by_site(
    database: Database, *, start: datetime, end: datetime
) -> list[tuple[str, int, int]]:
    """Each site's written-off money in the window: its code, how many, and how much.

    A group reads its losses the way it reads its tax: one row per site, added up from the
    same rows the per-carrier report reads.
    """

    return [
        (
            facility.code,
            len(rows),
            sum(row.amount_cents for row in rows),
        )
        for facility in repositories.facilities.list_all(database)
        for rows in [write_off_rows(database, facility.id, start=start, end=end)]
    ]
