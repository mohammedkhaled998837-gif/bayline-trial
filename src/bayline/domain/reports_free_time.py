"""The free time a site gives away, measured on the visits that have finished.

A detention contract buys the carrier a window before the clock starts: an hour, two hours,
a shift. That window is what the site sells, and how much of each stay falls inside it is the
question behind every argument about a bill. A trailer that left inside its free time cost
nothing and used up part of the window; a trailer that overstayed used all of it and more.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.reports_money_dates import month_start_of


@dataclass(frozen=True, slots=True)
class FreeTimeVisit:
    """One finished stay, with the window its contract allowed and what it used."""

    trailer_number: str
    carrier_id: str
    arrival_at: datetime
    dwell_minutes: int
    free_minutes: int

    @property
    def minutes_over_free(self) -> int:
        """Minutes the stay ran past the window, and nothing while it stayed inside it."""

        return max(0, self.dwell_minutes - self.free_minutes)

    @property
    def overstayed(self) -> bool:
        """Whether this stay ran past the window its contract allowed."""

        return self.minutes_over_free > 0


@dataclass(frozen=True, slots=True)
class CarrierFreeTime:
    """One carrier's finished stays: what the window gave and what the yard actually took."""

    carrier_id: str
    visits: int
    overstayed_visits: int
    dwell_minutes: int
    free_minutes: int
    minutes_over_free: int

    @property
    def overstayed_share(self) -> float:
        """The share of stays that ran past their window, from 0 to 1."""

        if not self.visits:
            return 0.0
        return self.overstayed_visits / self.visits


def free_time_by_carrier(rows: list[FreeTimeVisit]) -> list[CarrierFreeTime]:
    """Roll the finished stays up per carrier, the busiest account first.

    The window is counted once per visit, because a carrier's contract buys each stay its
    own free time: two trailers that each stayed an hour inside a two-hour window used four
    hours of window between them and overstayed neither.
    """

    buckets: dict[str, list[FreeTimeVisit]] = {}
    for row in rows:
        buckets.setdefault(row.carrier_id, []).append(row)
    rolled = [
        CarrierFreeTime(
            carrier_id=carrier_id,
            visits=len(group),
            overstayed_visits=sum(1 for row in group if row.overstayed),
            dwell_minutes=sum(row.dwell_minutes for row in group),
            free_minutes=sum(row.free_minutes for row in group),
            minutes_over_free=sum(row.minutes_over_free for row in group),
        )
        for carrier_id, group in buckets.items()
    ]
    return sorted(rolled, key=lambda row: (-row.visits, row.carrier_id))


@dataclass(frozen=True, slots=True)
class FreeTimeMonth:
    """One month's finished stays: the window they were given and what they used."""

    month_start: date
    visits: int
    overstayed_visits: int
    dwell_minutes: int
    free_minutes: int
    minutes_over_free: int


def free_time_months(rows: list[FreeTimeVisit], *, zone: str) -> list[FreeTimeMonth]:
    """The finished stays grouped by the month the trailer arrived, oldest month first.

    A yard that is getting slower shows it as a rising share of stays past their window, and
    the month a stay belongs to is the month it arrived in: a trailer that came in on the last
    day of March and left in April was March's arrival, on the same rule the dwell report uses.
    """

    buckets: dict[date, list[FreeTimeVisit]] = {}
    for row in rows:
        buckets.setdefault(month_start_of(row.arrival_at, zone), []).append(row)
    return [
        FreeTimeMonth(
            month_start=month,
            visits=len(group),
            overstayed_visits=sum(1 for row in group if row.overstayed),
            dwell_minutes=sum(row.dwell_minutes for row in group),
            free_minutes=sum(row.free_minutes for row in group),
            minutes_over_free=sum(row.minutes_over_free for row in group),
        )
        for month, group in sorted(buckets.items())
    ]
