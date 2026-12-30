"""A carrier's statement cut by week, month or quarter.

The statement is built once and then read at three distances; the cuts share one totalling
loop, so a week and the month it sits in cannot count a movement twice. They live apart from
the statement itself because the statement is what a carrier is sent and these are the ways
an operator reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bayline.domain.reports_money_dates import quarter_start_of
from bayline.domain.statements import (
    CREDIT,
    INVOICE,
    PAYMENT,
    REFUND,
    Statement,
    StatementLine,
)


@dataclass(frozen=True, slots=True)
class StatementWeek:
    """One week of a carrier's account, and the balance it left behind."""

    week_start: date
    opening_balance_cents: int
    billed_cents: int
    credited_cents: int
    paid_cents: int
    refunded_cents: int
    net_cents: int
    closing_balance_cents: int

    @property
    def period_start(self) -> date:
        """The day the period opens, so a week and a month print alike."""

        return self.week_start


@dataclass(frozen=True, slots=True)
class StatementMonth:
    """One calendar month of a carrier's account, and the balance it left behind."""

    month_start: date
    opening_balance_cents: int
    billed_cents: int
    credited_cents: int
    paid_cents: int
    refunded_cents: int
    net_cents: int
    closing_balance_cents: int

    @property
    def period_start(self) -> date:
        """The day the period opens, the name the weekly row answers to as well."""

        return self.month_start


def _statement_totals(
    statement: Statement,
    zone: str,
    start_of: Callable[[datetime], date],
) -> dict[date, list[StatementLine]]:
    """The statement's own lines, gathered by the period each movement fell in.

    One gathering serves the week cut and the month cut, so the two cannot place a
    movement differently: the only thing that differs is which day the movement belongs
    to. The lines keep their order inside a period, which is what makes the closing
    balance of a period the balance the statement itself shows at that point.
    """

    periods: dict[date, list[StatementLine]] = {}
    for line in statement.lines:
        periods.setdefault(start_of(line.occurred_at.astimezone(ZoneInfo(zone))), []).append(line)
    return periods


def _statement_rows(periods: dict[date, list[StatementLine]]) -> list[dict[str, int]]:
    """Add the movements of each period up into the figures a statement row carries."""

    rows: list[dict[str, int]] = []
    for _period, lines in sorted(periods.items()):
        rows.append(
            {
                "opening_balance_cents": lines[0].balance_cents - lines[0].amount_cents,
                "billed_cents": sum(line.amount_cents for line in lines if line.kind == INVOICE),
                "credited_cents": -sum(line.amount_cents for line in lines if line.kind == CREDIT),
                "paid_cents": -sum(line.amount_cents for line in lines if line.kind == PAYMENT),
                "refunded_cents": sum(line.amount_cents for line in lines if line.kind == REFUND),
                "net_cents": sum(line.amount_cents for line in lines),
                "closing_balance_cents": lines[-1].balance_cents,
            }
        )
    return rows


def statement_weeks(statement: Statement, zone: str) -> list[StatementWeek]:
    """The statement cut into weeks, oldest first, each with its own balance.

    A carrier that pays weekly asks a different question from one that pays monthly: not
    "what do I owe for the period" but "what did this week do to it". The weeks are built
    from the statement's own lines, so every figure here is one the statement already
    shows, and the closing balance of the last week is the statement's closing balance.
    """

    periods = _statement_totals(
        statement, zone, lambda local: local.date() - timedelta(days=local.weekday())
    )
    return [
        StatementWeek(week_start=week, **figures)
        for week, figures in zip(sorted(periods), _statement_rows(periods), strict=True)
    ]


def statement_months(statement: Statement, zone: str) -> list[StatementMonth]:
    """The statement cut into calendar months, oldest first, each with its balance.

    A site closing a month sends the carrier the same account the weekly page shows, one
    calendar further out. The rows come from the same gathering, so a month is exactly the
    movements the weeks inside it hold and no movement lands in two months.
    """

    periods = _statement_totals(statement, zone, lambda local: local.date().replace(day=1))
    return [
        StatementMonth(month_start=month, **figures)
        for month, figures in zip(sorted(periods), _statement_rows(periods), strict=True)
    ]


def statement_quarters(statement: Statement, zone: str) -> list[StatementMonth]:
    """The statement cut into calendar quarters, oldest first, each with its balance.

    The quarter is the same gathering read with the quarter's first day as the bucket, so a
    quarter is exactly the three months inside it and the closing balance of the last quarter
    is the statement's own closing balance.
    """

    periods = _statement_totals(statement, zone, lambda local: quarter_start_of(local, zone))
    return [
        StatementMonth(month_start=quarter, **figures)
        for quarter, figures in zip(sorted(periods), _statement_rows(periods), strict=True)
    ]
