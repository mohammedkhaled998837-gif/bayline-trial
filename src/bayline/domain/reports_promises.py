"""What carriers promised in a period, and how much of it they kept.

A promise is only useful if the site can look back on it: how many days it waited, how many
were kept, how many passed in silence. That is a count per carrier and a count per month, and
both are read from the same rows, so the two tables never disagree.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from bayline.domain.days import day_of
from bayline.domain.promises import BROKEN, KEPT, OPEN, Promise


@dataclass(frozen=True, slots=True)
class CarrierPromises:
    """One carrier's promises in a period: how they ended and what they were worth."""

    carrier_id: str
    promises: int
    kept: int
    broken: int
    open: int
    promised_cents: int
    kept_cents: int
    # The mean number of days between the promised day and the day the money was recorded,
    # over the promises that were kept. A promise kept on its day counts zero; one kept early
    # counts negative, which is a carrier that paid before it had to.
    kept_late_days: float | None = None


def promises_between(rows: list[Promise], *, start: date, end: date) -> list[Promise]:
    """The promises for a day inside ``[start, end)``, soonest day first."""

    return sorted(
        (row for row in rows if start <= row.promised_for < end),
        key=lambda row: (row.promised_for, row.id),
    )


def promises_by_carrier(rows: list[Promise], *, zone: str) -> list[CarrierPromises]:
    """The promises per carrier, the account that promised the most first.

    ``zone`` is the site's clock: the day a promise was kept is the day the site recorded the
    money on, which is the same calendar the promised day belongs to.
    """

    buckets: dict[str, list[Promise]] = {}
    for row in rows:
        buckets.setdefault(row.carrier_id, []).append(row)
    rolled = [
        CarrierPromises(
            carrier_id=carrier_id,
            promises=len(group),
            kept=sum(1 for row in group if row.state == KEPT),
            broken=sum(1 for row in group if row.state == BROKEN),
            open=sum(1 for row in group if row.state == OPEN),
            promised_cents=sum(row.amount_cents for row in group),
            kept_cents=sum(row.amount_cents for row in group if row.state == KEPT),
            kept_late_days=_kept_late_days(group, zone=zone),
        )
        for carrier_id, group in buckets.items()
    ]
    return sorted(rolled, key=lambda row: (-row.promised_cents, row.carrier_id))


def _kept_late_days(group: list[Promise], *, zone: str) -> float | None:
    """How late, on average, the promises this carrier kept were paid.

    A promise with no day it was kept on is not in the mean: an open promise has not been
    paid yet and a broken one never was, so neither says anything about how late this carrier
    is when it does pay.
    """

    late = [
        (day_of(row.kept_at, zone) - row.promised_for).days
        for row in group
        if row.state == KEPT and row.kept_at is not None
    ]
    if not late:
        return None
    return sum(late) / len(late)


@dataclass(frozen=True, slots=True)
class PromiseMonth:
    """One month's promises: how many were given, and how many held."""

    month_start: date
    promises: int
    kept: int
    broken: int
    open: int
    promised_cents: int


def promise_months(rows: list[Promise]) -> list[PromiseMonth]:
    """The promises grouped by the month they were promised for, oldest month first.

    The month comes from the promised day itself, which is already the site's calendar day,
    so a promise for the first of April counts in April however early it was given.
    """

    buckets: dict[date, list[Promise]] = {}
    for row in rows:
        buckets.setdefault(row.promised_for.replace(day=1), []).append(row)
    return [
        PromiseMonth(
            month_start=month,
            promises=len(group),
            kept=sum(1 for row in group if row.state == KEPT),
            broken=sum(1 for row in group if row.state == BROKEN),
            open=sum(1 for row in group if row.state == OPEN),
            promised_cents=sum(row.amount_cents for row in group),
        )
        for month, group in sorted(buckets.items())
    ]


def promises_past_their_day(rows: list[Promise], *, today: date) -> list[Promise]:
    """The promises whose day has passed and nobody has closed, soonest day first.

    These are the accounts that need a call this morning: the carrier named a day, the day
    went by, and the promise is still open. A promise that was kept or broken is history and
    is left out, because the site already knows how it ended.
    """

    return sorted(
        (row for row in rows if row.state == OPEN and row.promised_for < today),
        key=lambda row: (row.promised_for, row.id),
    )
