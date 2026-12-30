"""Money the site is holding, cut the two ways a bookkeeper asks for it.

A receipt no invoice was charged with is the carrier's money in the site's hands. Whose it is
and how old it is are two different cuts of the same list, so both live here, and both take the
rows `payment unapplied` prints so neither can hold money the list does not show.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from bayline.domain.payments import Payment
from bayline.domain.reports_money_dates import month_start_of


@dataclass(frozen=True, slots=True)
class HeldByCarrier:
    """Money one carrier is holding with a site, and how long it has sat there.

    A receipt that no invoice was charged with is the carrier's money in the site's
    hands. Rolled up per carrier it answers the question a bookkeeper asks before
    closing a month: whose money is this, how much of it, and since when.
    """

    carrier_id: str
    name: str
    receipt_count: int
    held_cents: int
    oldest_held_on: date
    oldest_days: int

    @property
    def average_cents(self) -> int:
        """What one receipt of this carrier's holds on average, to the cent."""

        if self.receipt_count == 0:
            return 0
        return self.held_cents // self.receipt_count


@dataclass(frozen=True, slots=True)
class HeldMonth:
    """Money that arrived in one calendar month and is still held.

    The month is the month the cheque landed, not the month the report is read, because
    the question a bookkeeper asks is how old the money is: a March cheque still held in
    June is three months of somebody's cash sitting in the wrong account.
    """

    month_start: date
    receipt_count: int
    held_cents: int
    oldest_days: int

    @property
    def period_start(self) -> date:
        """The day the month opens, the name the carrier row answers to as well."""

        return self.month_start


def held_by_month(
    *, holding: list[tuple[Payment, int]], zone: str, as_of: datetime
) -> list[HeldMonth]:
    """Group the receipts still holding money by the month the money arrived, oldest first.

    ``holding`` is the list `payment unapplied` prints, so the month cut and the list can
    never hold different money, and the age is counted in the site's own days.
    """

    clock = ZoneInfo(zone)
    today = as_of.astimezone(clock).date()
    counts: dict[date, int] = {}
    totals: dict[date, int] = {}
    oldest: dict[date, date] = {}
    for receipt, left in holding:
        arrived = receipt.received_at.astimezone(clock).date()
        month = month_start_of(receipt.received_at, zone)
        counts[month] = counts.get(month, 0) + 1
        totals[month] = totals.get(month, 0) + left
        if month not in oldest or arrived < oldest[month]:
            oldest[month] = arrived
    return [
        HeldMonth(
            month_start=month,
            receipt_count=count,
            held_cents=totals[month],
            oldest_days=max(0, (today - oldest[month]).days),
        )
        for month, count in sorted(counts.items())
    ]


def held_by_carrier(
    *,
    holding: list[tuple[Payment, int]],
    names: dict[str, str],
    zone: str,
    as_of: datetime,
) -> list[HeldByCarrier]:
    """Roll the receipts still holding money up per carrier, the largest holding first.

    ``holding`` is the list `payment unapplied` prints - a receipt and what is left on
    it - so the roll-up and the list can never hold different money. Age is counted in
    the site's own days, from the day the money arrived to ``as_of``: a receipt that
    landed yesterday is one day old, not zero.
    """

    clock = ZoneInfo(zone)
    today = as_of.astimezone(clock).date()
    counts: dict[str, int] = {}
    totals: dict[str, int] = {}
    oldest: dict[str, date] = {}
    for receipt, left in holding:
        counts[receipt.carrier_id] = counts.get(receipt.carrier_id, 0) + 1
        totals[receipt.carrier_id] = totals.get(receipt.carrier_id, 0) + left
        arrived = receipt.received_at.astimezone(clock).date()
        if receipt.carrier_id not in oldest or arrived < oldest[receipt.carrier_id]:
            oldest[receipt.carrier_id] = arrived
    rolled = [
        HeldByCarrier(
            carrier_id=carrier_id,
            name=names.get(carrier_id, carrier_id),
            receipt_count=count,
            held_cents=totals[carrier_id],
            oldest_held_on=oldest[carrier_id],
            oldest_days=max(0, (today - oldest[carrier_id]).days),
        )
        for carrier_id, count in counts.items()
    ]
    return sorted(rolled, key=lambda carrier: (-carrier.held_cents, carrier.name))
