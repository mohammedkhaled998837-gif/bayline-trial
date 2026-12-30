"""Aging and refund rollups: the same outstanding money, cut by age and by period."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.refunds import Refund
from bayline.domain.reports_money_dates import (
    month_start_of,
    quarter_start_of,
    week_start_of,
)


@dataclass(frozen=True, slots=True)
class RefundSummary:
    """Money sent back to one carrier over a period.

    ``on_account_cents`` is the part that came back out of money the carrier had paid
    that no invoice used; the rest came off an invoice's own money. The two are
    different questions - one is a deposit going home, the other reopens a bill - so
    they are reported apart rather than as one total.
    """

    carrier_id: str
    refunds: int
    total_cents: int
    on_account_cents: int = 0


@dataclass(frozen=True, slots=True)
class RefundWeek:
    """Money sent back in one week, and how much of it came out of money on account."""

    week_start: date
    refunds: int
    total_cents: int
    on_account_cents: int

    @property
    def period_start(self) -> date:
        """The day the week opens, so a week and a month print alike."""

        return self.week_start


@dataclass(frozen=True, slots=True)
class RefundMonth:
    """Money sent back in one calendar month, and how much came out of money on account."""

    month_start: date
    refunds: int
    total_cents: int
    on_account_cents: int

    @property
    def period_start(self) -> date:
        """The day the month opens, the name the week row answers to as well."""

        return self.month_start


def _refund_totals(
    refunds: list[Refund], zone: str, start_of: Callable[[datetime, str], date]
) -> dict[date, list[int]]:
    """Add the refunds up by the period each one went out in.

    One loop serves the week cut and the month cut, so the two cannot count a refund twice
    or drop one; the only difference is which day the money left belongs to.
    ``on_account_cents`` keeps the split the per-carrier summary makes: money that came back
    out of a deposit is a different question from money that reopens a bill.
    """

    totals: dict[date, list[int]] = {}
    for refund in refunds:
        bucket = totals.setdefault(start_of(refund.refunded_at, zone), [0, 0, 0])
        bucket[0] += 1
        bucket[1] += refund.amount_cents
        if refund.invoice_id is None:
            bucket[2] += refund.amount_cents
    return totals


def refund_weeks(*, refunds: list[Refund], zone: str) -> list[RefundWeek]:
    """Refunds grouped by the week they went out, oldest week first.

    A refund is dated when the money left, not when the invoice it reopens was billed, so
    the week is the week of the refund itself.
    """

    totals = _refund_totals(refunds, zone, week_start_of)
    return [
        RefundWeek(
            week_start=week,
            refunds=values[0],
            total_cents=values[1],
            on_account_cents=values[2],
        )
        for week, values in sorted(totals.items())
    ]


def refund_months(*, refunds: list[Refund], zone: str) -> list[RefundMonth]:
    """Refunds grouped by the calendar month they went out in, oldest month first.

    A site closing a month wants what it sent back in that month, on the same rule the week
    cut uses, so a month is exactly the sum of the weeks inside it.
    """

    totals = _refund_totals(refunds, zone, month_start_of)
    return [
        RefundMonth(
            month_start=month,
            refunds=values[0],
            total_cents=values[1],
            on_account_cents=values[2],
        )
        for month, values in sorted(totals.items())
    ]


def refund_quarters(*, refunds: list[Refund], zone: str) -> list[RefundMonth]:
    """Refunds grouped by the calendar quarter they went out in, oldest quarter first.

    The quarter carries the first day of the quarter in ``month_start``, the same field the
    month cut fills, so the table, the JSON and the page name a period one way. It is the
    same loop with another bucket, which is what makes a quarter the three months inside it.
    """

    totals = _refund_totals(refunds, zone, quarter_start_of)
    return [
        RefundMonth(
            month_start=quarter,
            refunds=values[0],
            total_cents=values[1],
            on_account_cents=values[2],
        )
        for quarter, values in sorted(totals.items())
    ]


def refund_summary(*, refunds: list[Refund]) -> list[RefundSummary]:
    """Money sent back per carrier, most refunded first.

    A carrier asks "what did you send us back this month" and the answer is one
    row per carrier rather than a list of rows: the count and the total, from the
    same refunds the statement prints one by one.
    """

    totals: dict[str, list[int]] = {}
    for refund in refunds:
        entry = totals.setdefault(refund.carrier_id, [0, 0, 0])
        entry[0] += 1
        entry[1] += refund.amount_cents
        if refund.payment_id is not None:
            entry[2] += refund.amount_cents
    return [
        RefundSummary(
            carrier_id=carrier_id,
            refunds=values[0],
            total_cents=values[1],
            on_account_cents=values[2],
        )
        for carrier_id, values in sorted(totals.items(), key=lambda item: (-item[1][1], item[0]))
    ]
