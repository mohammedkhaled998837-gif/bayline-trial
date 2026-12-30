"""The cash cuts: money in and out sliced by month, quarter and week.

One rule for the slice: what came in less what went back, with the part still unapplied
carried beside it, so a month's net and the held figure can never disagree.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.reports_money import (
    CashRow,
    WeekSlice,
)
from bayline.domain.reports_money_dates import (
    month_start_of,
    quarter_start_of,
    week_start_of,
)


@dataclass(frozen=True, slots=True)
class MonthSlice:
    """One calendar month of a site's cash, and the money it left held."""

    month_start: date
    receipts_cents: int
    refunds_cents: int
    held_cents: int

    @property
    def net_cents(self) -> int:
        """Receipts less refunds: the same rule the weekly view uses."""

        return self.receipts_cents - self.refunds_cents


def _slice_totals(
    rows: list[CashRow], zone: str, start_of: Callable[[datetime, str], date]
) -> list[MonthSlice]:
    """Add a period's cash rows up per bucket, oldest bucket first.

    One loop serves every cut: the bucket is the only thing that changes, so a quarter is
    the sum of the months inside it by construction rather than by a second calculation.
    """

    totals: dict[date, list[int]] = {}
    for row in rows:
        bucket = totals.setdefault(start_of(row.received_at, zone), [0, 0, 0])
        if row.kind == "refund":
            bucket[1] += row.amount_cents
            continue
        bucket[0] += row.amount_cents
        bucket[2] += row.unapplied_cents
    return [
        MonthSlice(
            month_start=month,
            receipts_cents=figures[0],
            refunds_cents=figures[1],
            held_cents=figures[2],
        )
        for month, figures in sorted(totals.items())
    ]


def month_slices(*, rows: list[CashRow], zone: str) -> list[MonthSlice]:
    """Group a period's cash rows by the month they landed in, oldest month first.

    The rows are the ones `report cash` prints and the net is receipts less refunds, the
    same rule the weekly view follows: a month and the weeks inside it cannot disagree.
    """

    return _slice_totals(rows, zone, month_start_of)


def quarter_slices(*, rows: list[CashRow], zone: str) -> list[MonthSlice]:
    """The same rows grouped by the calendar quarter they landed in, oldest first.

    ``month_start`` carries the first day of the quarter, so the table, the JSON and the
    file name it the same way and a quarter is exactly the three months inside it.
    """

    return _slice_totals(rows, zone, quarter_start_of)


def week_slices(*, rows: list[CashRow], zone: str) -> list[WeekSlice]:
    """Group a period's cash rows by the week they landed in, oldest week first.

    It is the same rows `report cash` prints, so a week's total and the rows behind it
    cannot disagree, and the net follows the one rule receipts less refunds.
    """

    totals: dict[date, list[int]] = {}
    for row in rows:
        bucket = totals.setdefault(week_start_of(row.received_at, zone), [0, 0, 0])
        if row.kind == "refund":
            bucket[1] += row.amount_cents
            continue
        bucket[0] += row.amount_cents
        bucket[2] += row.unapplied_cents
    return [
        WeekSlice(
            week_start=week,
            receipts_cents=figures[0],
            refunds_cents=figures[1],
            held_cents=figures[2],
        )
        for week, figures in sorted(totals.items())
    ]
