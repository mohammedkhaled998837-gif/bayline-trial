"""The money a site stopped carrying, added up for a period.

A write-off is a loss the site decided on, so it is read two ways: per carrier, because the
decision is about an account, and in total, because the month's loss is one figure the books
need. Both come from the same rows, so the total is the sum of what the rows say.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.reports_money_dates import month_start_of
from bayline.domain.write_offs import WriteOff


@dataclass(frozen=True, slots=True)
class CarrierWriteOffs:
    """One carrier's written-off money in a period."""

    carrier_id: str
    write_offs: int
    amount_cents: int
    oldest: datetime


def write_offs_between(rows: list[WriteOff], *, start: datetime, end: datetime) -> list[WriteOff]:
    """The write-offs dated inside ``[start, end)``, oldest first."""

    return sorted(
        (row for row in rows if start <= row.written_at < end),
        key=lambda row: (row.written_at, row.id),
    )


def write_offs_by_carrier(rows: list[WriteOff]) -> list[CarrierWriteOffs]:
    """The rows per carrier, the account that cost the most first."""

    buckets: dict[str, list[WriteOff]] = {}
    for row in rows:
        buckets.setdefault(row.carrier_id, []).append(row)
    rolled = [
        CarrierWriteOffs(
            carrier_id=carrier_id,
            write_offs=len(group),
            amount_cents=sum(row.amount_cents for row in group),
            oldest=min(row.written_at for row in group),
        )
        for carrier_id, group in buckets.items()
    ]
    return sorted(rolled, key=lambda row: (-row.amount_cents, row.carrier_id))


@dataclass(frozen=True, slots=True)
class WriteOffMonth:
    """One month's written-off money: how many decisions and what they cost."""

    month_start: date
    write_offs: int
    amount_cents: int


def write_off_months(rows: list[WriteOff], *, zone: str) -> list[WriteOffMonth]:
    """The write-offs grouped by the month they were written in, oldest month first.

    The month is the site's, read from the day the decision was taken, so a debt written off
    on the last night of March belongs to March.
    """

    buckets: dict[date, list[WriteOff]] = {}
    for row in rows:
        buckets.setdefault(month_start_of(row.written_at, zone), []).append(row)
    return [
        WriteOffMonth(
            month_start=month,
            write_offs=len(group),
            amount_cents=sum(row.amount_cents for row in group),
        )
        for month, group in sorted(buckets.items())
    ]
