"""The ageing trend: the age bands at each close, so a site can see money getting older.

A single-day ageing report says what is owed today. The trend says whether the same money is
drifting into the oldest band, which is the question a board asks. Every row is one run of the
same ageing calculation at the last instant of a month or a quarter, so the trend cannot age
money by a rule the daily report does not use.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from bayline.domain.reports_money_aging import (
    AgingBucket,
    AgingMonth,
    months_back,
)
from bayline.services.reports_carriers import aging_report
from bayline.store.db import Database


def aging_months_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    months: int = 6,
    carrier_id: str | None = None,
) -> list[AgingMonth]:
    """The age bands at each of the last few month ends, oldest month first.

    Each row is one run of ``aging_report`` at that month's last instant, so the trend is made
    of the same calculation the single-day report uses and a site cannot be told its money is
    aging faster by one report and not by the other. The month ends are read in the zone of
    the ``as_of`` instant, which is the site's own clock.
    """

    zone = as_of.tzinfo
    last = as_of.date().replace(day=1)
    rows: list[AgingMonth] = []
    for step in range(months - 1, -1, -1):
        year, month = months_back(last, step)
        end_of_month = _last_instant_of(year, month, zone)
        buckets = aging_report(database, facility_id, as_of=end_of_month, carrier_id=carrier_id)
        bands = _bands(buckets)
        rows.append(AgingMonth(month_end=end_of_month.date(), bands=bands))
    return rows


def aging_quarters_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    quarters: int = 4,
    carrier_id: str | None = None,
) -> list[AgingMonth]:
    """The age bands at each of the last few quarter ends, oldest quarter first.

    Same calculation as the month trend, run at the last instant of each calendar quarter:
    a board reading the money four times a year gets the bands it would have got by running
    the single-day report on the last day of the quarter, not a second ageing rule.
    """

    zone = as_of.tzinfo
    last = as_of.date().replace(day=1)
    current_quarter = 3 * ((last.month - 1) // 3) + 1
    rows: list[AgingMonth] = []
    for step in range(quarters - 1, -1, -1):
        year, month = months_back(last.replace(month=current_quarter), 3 * step)
        closing = month + 2
        if closing > 12:
            year, closing = year + 1, closing - 12
        end_of_quarter = _last_instant_of(year, closing, zone)
        buckets = aging_report(database, facility_id, as_of=end_of_quarter, carrier_id=carrier_id)
        rows.append(AgingMonth(month_end=end_of_quarter.date(), bands=_bands(buckets)))
    return rows


def _bands(buckets: list[AgingBucket]) -> tuple[int, int, int, int]:
    """The four bucket totals, padded so a band that came back short still has its zero."""

    totals = [bucket.total_cents for bucket in buckets]
    padded = [*totals, 0, 0, 0, 0][:4]
    return (padded[0], padded[1], padded[2], padded[3])


def _last_instant_of(year: int, month: int, zone: object) -> datetime:
    """The last instant of a calendar month, in the zone the caller is reading days in."""

    if month == 12:
        following = datetime(year + 1, 1, 1, tzinfo=zone)  # type: ignore[arg-type]
    else:
        following = datetime(year, month + 1, 1, tzinfo=zone)  # type: ignore[arg-type]
    return following - timedelta(microseconds=1)
