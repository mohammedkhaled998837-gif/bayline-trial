"""Billed detention, cut by the period the trailer left in.

Detention is charged for time a trailer stood on the site, so the week or month a line belongs
to is the one the clock stopped in. The cuts take the same invoice lines, so a week, a month and
a carrier's month can never count a line differently.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.invoicing import (
    Invoice,
    charged,
)
from bayline.domain.reports_money_dates import (
    month_start_of,
    quarter_start_of,
    week_start_of,
)


@dataclass(frozen=True, slots=True)
class DetentionSummary:
    """Detention billed for one carrier over a period."""

    carrier_id: str
    invoices: int
    lines: int
    billable_minutes: int
    total_cents: int


@dataclass(frozen=True, slots=True)
class DetentionWeek:
    """Detention billed for the visits that ended in one week."""

    week_start: date
    lines: int
    billable_minutes: int
    total_cents: int

    @property
    def period_start(self) -> date:
        """The day the period opens, so a week and a month can be printed alike."""

        return self.week_start


@dataclass(frozen=True, slots=True)
class DetentionMonth:
    """Detention billed for the visits that ended in one calendar month."""

    month_start: date
    lines: int
    billable_minutes: int
    total_cents: int

    @property
    def period_start(self) -> date:
        """The day the period opens, the same name the weekly row answers to."""

        return self.month_start


def _detention_totals(
    *,
    invoices: list[Invoice],
    departures: dict[str, datetime],
    zone: str,
    start_of: Callable[[datetime, str], date],
) -> dict[date, list[int]]:
    """Add the billed detention lines up by the period the trailer left in.

    One loop serves the week cut and the month cut, so the two can never count a line
    twice or drop one: the only thing that differs between them is which day the clock
    stopped belongs to. Only invoices that still stand are counted, the rule the
    per-carrier summary uses - a draft was never sent and a void was taken back.
    """

    totals: dict[date, list[int]] = {}
    for invoice in invoices:
        if not charged(invoice):
            continue
        for line in invoice.lines:
            left_at = departures.get(line.appointment_id or "")
            bucket = start_of(left_at or invoice.period_start, zone)
            entry = totals.setdefault(bucket, [0, 0, 0])
            entry[0] += 1
            entry[1] += line.quantity_minutes
            entry[2] += line.amount_cents
    return totals


def detention_weeks(
    *,
    invoices: list[Invoice],
    departures: dict[str, datetime],
    zone: str,
) -> list[DetentionWeek]:
    """Billed detention grouped by the week the trailer left.

    Detention is charged for time a trailer stood on the site, so the week it belongs
    to is the week the clock stopped, not the week the invoice was drawn. ``departures``
    maps an appointment id to the moment that trailer left; a line whose visit cannot
    be found falls back to the invoice's period start, which is the week the bill opens
    and the only date the row itself carries.
    """

    totals = _detention_totals(
        invoices=invoices, departures=departures, zone=zone, start_of=week_start_of
    )
    return [
        DetentionWeek(
            week_start=week,
            lines=values[0],
            billable_minutes=values[1],
            total_cents=values[2],
        )
        for week, values in sorted(totals.items())
    ]


@dataclass(frozen=True, slots=True)
class DetentionQuarter:
    """Detention billed for the visits that ended in one calendar quarter."""

    quarter_start: date
    lines: int
    billable_minutes: int
    total_cents: int

    @property
    def period_start(self) -> date:
        """The day the quarter opens, the name every other roll-up row answers to."""

        return self.quarter_start


def detention_months(
    *,
    invoices: list[Invoice],
    departures: dict[str, datetime],
    zone: str,
) -> list[DetentionMonth]:
    """Billed detention grouped by the month the trailer left, oldest month first.

    A site closing a month asks the same question the weekly page answers, one calendar
    further out, and gets it from the same loop, so a month is exactly the sum of the
    weeks inside it.
    """

    totals = _detention_totals(
        invoices=invoices, departures=departures, zone=zone, start_of=month_start_of
    )
    return [
        DetentionMonth(
            month_start=month,
            lines=values[0],
            billable_minutes=values[1],
            total_cents=values[2],
        )
        for month, values in sorted(totals.items())
    ]


def detention_summary(*, invoices: list[Invoice]) -> list[DetentionSummary]:
    """Billed detention per carrier, counting only invoices that still stand.

    A draft was never sent and a void was taken back, so neither is billed
    detention: counting them would report work nobody was ever charged for.
    """

    totals: dict[str, list[int]] = {}
    for invoice in invoices:
        if not charged(invoice):
            continue
        entry = totals.setdefault(invoice.carrier_id, [0, 0, 0, 0])
        entry[0] += 1
        for line in invoice.lines:
            entry[1] += 1
            entry[2] += line.quantity_minutes
        entry[3] += invoice.total_cents
    return [
        DetentionSummary(
            carrier_id=carrier_id,
            invoices=values[0],
            lines=values[1],
            billable_minutes=values[2],
            total_cents=values[3],
        )
        for carrier_id, values in sorted(totals.items())
    ]


def detention_quarters(
    *,
    invoices: list[Invoice],
    departures: dict[str, datetime],
    zone: str,
) -> list[DetentionQuarter]:
    """Billed detention grouped by the quarter the trailer left, oldest quarter first.

    The quarter is three calendar months, so this is the month loop with the quarter's first
    day as the bucket: a quarter is exactly the sum of the months inside it, and the site's
    quarterly review reads the same numbers as its monthly close.
    """

    totals = _detention_totals(
        invoices=invoices, departures=departures, zone=zone, start_of=quarter_start_of
    )
    return [
        DetentionQuarter(
            quarter_start=quarter,
            lines=values[0],
            billable_minutes=values[1],
            total_cents=values[2],
        )
        for quarter, values in sorted(totals.items())
    ]
