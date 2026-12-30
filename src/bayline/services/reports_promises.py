"""Which days carriers said they would pay on, read for a period.

One repository read, then the domain cuts it: the per-carrier table, the month table and the
group's per-site total are three readings of the same list.
"""

from __future__ import annotations

from datetime import date

from bayline.domain.promises import Promise
from bayline.domain.reports_promises import (
    CarrierPromises,
    PromiseMonth,
    promise_months,
    promises_between,
    promises_by_carrier,
    promises_past_their_day,
)
from bayline.services.billing import outstanding_cents
from bayline.store import repositories
from bayline.store.db import Database


def promise_rows(
    database: Database,
    facility_id: str,
    *,
    start: date,
    end: date,
    carrier_id: str | None = None,
) -> list[Promise]:
    """Every promise at a site for a day inside the window, soonest day first."""

    return promises_between(
        [
            row
            for row in repositories.promises.list_for_facility(database, facility_id)
            if carrier_id is None or row.carrier_id == carrier_id
        ],
        start=start,
        end=end,
    )


def promise_report(
    database: Database,
    facility_id: str,
    *,
    start: date,
    end: date,
    carrier_id: str | None = None,
) -> list[CarrierPromises]:
    """The promises per carrier for the window."""

    facility = repositories.facilities.get(database, facility_id)
    return promises_by_carrier(
        promise_rows(database, facility_id, start=start, end=end, carrier_id=carrier_id),
        zone=facility.timezone,
    )


def promise_months_report(
    database: Database,
    facility_id: str,
    *,
    start: date,
    end: date,
    carrier_id: str | None = None,
) -> list[PromiseMonth]:
    """The same promises, cut by the month they were promised for."""

    return promise_months(
        promise_rows(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    )


def promises_by_site(
    database: Database, *, start: date, end: date
) -> list[tuple[str, int, int, int]]:
    """Each site's promises in the window: its code, how many, how many held, how much.

    A group reads its collections the way it reads its losses: one row per site, added up
    from the same rows the per-carrier report reads.
    """

    return [
        (
            facility.code,
            len(rows),
            sum(1 for row in rows if row.state == "kept"),
            sum(row.amount_cents for row in rows),
        )
        for facility in repositories.facilities.list_all(database)
        for rows in [promise_rows(database, facility.id, start=start, end=end)]
    ]


def past_their_day(
    database: Database,
    facility_id: str,
    *,
    today: date,
    carrier_id: str | None = None,
) -> list[Promise]:
    """The promises at a site whose day has passed and that nobody has closed.

    The window is not asked for: a promise that is still open after its day is late however
    old it is, so the read is over every promise the site holds. A promise whose bill was
    paid anyway is left out - the carrier kept its word, just early, and there is nothing to
    call about.
    """

    return [
        row
        for row in promises_past_their_day(
            [
                row
                for row in repositories.promises.list_for_facility(database, facility_id)
                if carrier_id is None or row.carrier_id == carrier_id
            ],
            today=today,
        )
        if outstanding_cents(database, row.invoice_id) > 0
    ]


def promise_csv(rows: list[Promise]) -> str:
    """The promises as CSV, one row each, in the order the table prints them."""

    lines = ["carrier_id,invoice_id,amount_cents,promised_for,state,note"]
    for row in rows:
        lines.append(
            f"{row.carrier_id},{row.invoice_id},{row.amount_cents},"
            f"{row.promised_for.isoformat()},{row.state},{row.note}"
        )
    return "\n".join(lines) + "\n"


def past_their_day_by_site(database: Database, *, today: date) -> list[tuple[str, int, int]]:
    """Each site's promises whose day passed and nobody closed: code, how many, how much.

    A group reads its morning calls the way it reads its losses: one row per site, added up
    from the same rows the per-carrier list reads.
    """

    return [
        (
            facility.code,
            len(rows),
            sum(row.amount_cents for row in rows),
        )
        for facility in repositories.facilities.list_all(database)
        for rows in [past_their_day(database, facility.id, today=today)]
    ]
