"""How long a carrier takes to pay, in days.

An invoice knows when it went out and when the money landed, so the gap between the two is
the only honest measure of collection speed a site has. It is read per carrier over a period
so an operator can see which account is stretching and by how many days, and it is weighted
by money at the site level because one large slow invoice matters more than a small one.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.reports_money_dates import month_start_of, quarter_start_of

SECONDS_PER_DAY = 86400


@dataclass(frozen=True, slots=True)
class PaidInvoice:
    """One invoice that went out and came back paid, with the gap between."""

    invoice_id: str
    carrier_id: str
    number: str
    issued_at: datetime
    paid_at: datetime
    total_cents: int

    @property
    def days_to_pay(self) -> float:
        """Days from the invoice going out to the money arriving."""

        return (self.paid_at - self.issued_at).total_seconds() / SECONDS_PER_DAY


@dataclass(frozen=True, slots=True)
class CarrierCollection:
    """One carrier's paid invoices in a period, and how fast they were paid."""

    carrier_id: str
    invoices: int
    total_cents: int
    average_days: float
    weighted_days: float
    fastest_days: float
    slowest_days: float


@dataclass(frozen=True, slots=True)
class Collection:
    """A site's collection speed in a period: the rows, the carriers, and the one figure."""

    rows: tuple[PaidInvoice, ...]
    carriers: tuple[CarrierCollection, ...]
    total_cents: int
    average_days: float
    weighted_days: float


def paid_between(
    invoices: list[tuple[str, str, str, datetime | None, datetime | None, int]],
    *,
    start: datetime,
    end: datetime,
) -> list[PaidInvoice]:
    """The invoices paid inside ``[start, end)``, oldest payment first.

    A paid invoice with no issue date is left out rather than counted as zero days: there is
    no gap to measure, and a zero would drag the average down as if it had been paid on the
    day it was raised. An invoice a refund pushed back to owing has no payment date at all,
    so it drops out by the same rule.
    """

    rows = [
        PaidInvoice(
            invoice_id=invoice_id,
            carrier_id=carrier_id,
            number=number,
            issued_at=issued_at,
            paid_at=paid_at,
            total_cents=total_cents,
        )
        for invoice_id, carrier_id, number, issued_at, paid_at, total_cents in invoices
        if paid_at is not None and issued_at is not None and start <= paid_at < end
    ]
    return sorted(rows, key=lambda row: (row.paid_at, row.invoice_id))


def collection(rows: list[PaidInvoice]) -> Collection:
    """Cut the paid invoices per carrier and total the site's own speed once."""

    by_carrier: dict[str, list[PaidInvoice]] = {}
    for row in rows:
        by_carrier.setdefault(row.carrier_id, []).append(row)
    carriers = tuple(
        _carrier_row(carrier_id, group) for carrier_id, group in sorted(by_carrier.items())
    )
    total_cents = sum(row.total_cents for row in rows)
    return Collection(
        rows=tuple(rows),
        carriers=carriers,
        total_cents=total_cents,
        average_days=_plain_average(rows),
        weighted_days=_weighted_average(rows),
    )


def _carrier_row(carrier_id: str, rows: list[PaidInvoice]) -> CarrierCollection:
    days = [row.days_to_pay for row in rows]
    return CarrierCollection(
        carrier_id=carrier_id,
        invoices=len(rows),
        total_cents=sum(row.total_cents for row in rows),
        average_days=_plain_average(rows),
        weighted_days=_weighted_average(rows),
        fastest_days=min(days),
        slowest_days=max(days),
    )


def _plain_average(rows: list[PaidInvoice]) -> float:
    """The average gap, counting every invoice once."""

    if not rows:
        return 0.0
    return sum(row.days_to_pay for row in rows) / len(rows)


def _weighted_average(rows: list[PaidInvoice]) -> float:
    """The average gap, counting each invoice by the money it carried.

    This is the site's real collection speed: a month of small invoices paid at once does
    not hide one large one that sat for ninety days.
    """

    total_cents = sum(row.total_cents for row in rows)
    if not rows or total_cents <= 0:
        return 0.0
    return sum(row.days_to_pay * row.total_cents for row in rows) / total_cents


@dataclass(frozen=True, slots=True)
class CollectionMonth:
    """One month's payments, and how fast the money that landed in it was paid."""

    month_start: date
    invoices: int
    total_cents: int
    average_days: float
    weighted_days: float


def collection_months(rows: list[PaidInvoice], *, zone: str) -> list[CollectionMonth]:
    """The paid invoices grouped by the month the money landed in, oldest month first.

    A site that is getting slower shows it month by month even when the quarter looks flat,
    so the cut is on the payment date in the site's own clock, the same rule the cash report
    uses to name a month.
    """

    return _bucketed(rows, zone=zone, start_of=month_start_of)


def collection_quarters(rows: list[PaidInvoice], *, zone: str) -> list[CollectionMonth]:
    """The same payments, grouped by the quarter the money landed in.

    The quarter carries the first day of the quarter in ``month_start``, the same field the
    month cut fills, so the table, the JSON and the export name a period one way. It is the
    month loop with another bucket, which is what makes a quarter the three months inside it.
    """

    return _bucketed(rows, zone=zone, start_of=quarter_start_of)


def _bucketed(
    rows: list[PaidInvoice], *, zone: str, start_of: Callable[[datetime, str], date]
) -> list[CollectionMonth]:
    buckets: dict[date, list[PaidInvoice]] = {}
    for row in rows:
        buckets.setdefault(start_of(row.paid_at, zone), []).append(row)
    return [
        CollectionMonth(
            month_start=period,
            invoices=len(group),
            total_cents=sum(row.total_cents for row in group),
            average_days=_plain_average(group),
            weighted_days=_weighted_average(group),
        )
        for period, group in sorted(buckets.items())
    ]
