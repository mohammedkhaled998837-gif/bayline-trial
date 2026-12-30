"""Detention pages: the same money, cut by month and quarter.

Split out of :mod:`bayline.domain.documents` so each page family keeps its own
module; the fixed-width helpers live in :mod:`bayline.domain.documents_layout`.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.detention_reports import DetentionMonth, DetentionQuarter, DetentionWeek
from bayline.domain.documents_layout import WIDTH, amount_rows, pair, stamp
from bayline.domain.facilities import Facility
from bayline.money import format_usd


def render_detention_slices(
    rows: list[DetentionWeek] | list[DetentionMonth] | list[DetentionQuarter],
    *,
    facility: Facility,
    start: datetime,
    end: datetime,
    title: str,
    label: str,
    column: str,
) -> str:
    """Render detention cut by a period, as the page a site keeps beside its cash.

    The page answers what the monthly bill cannot: which periods the site actually
    earned its detention in. The trailer left in the period shown, so a quiet one is a
    period the yard was clear, not a period the paperwork was late.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append(title)
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append("=" * WIDTH)
    lines.append(pair(column, "Billed", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        text = f"{row.period_start.isoformat()} ({row.lines} lines, {row.billable_minutes} min)"
        lines.extend(amount_rows(text, row.total_cents))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            label,
            format_usd(sum(row.total_cents for row in rows)),
            left_width=56,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_detention_weeks(
    weeks: list[DetentionWeek], *, facility: Facility, start: datetime, end: datetime
) -> str:
    """Render detention billed week by week, the page a site keeps beside its cash."""

    return render_detention_slices(
        weeks,
        facility=facility,
        start=start,
        end=end,
        title="DETENTION BY WEEK",
        label="Billed in the window",
        column="Week of",
    )


def render_detention_months(
    months: list[DetentionMonth], *, facility: Facility, start: datetime, end: datetime
) -> str:
    """Render detention billed month by month, the page a site closes a month with."""

    return render_detention_slices(
        months,
        facility=facility,
        start=start,
        end=end,
        title="DETENTION BY MONTH",
        label="Billed in the window",
        column="Month of",
    )


def render_detention_quarters(
    quarters: list[DetentionQuarter], *, facility: Facility, start: datetime, end: datetime
) -> str:
    """Render detention billed quarter by quarter, the page a site reviews a quarter with."""

    return render_detention_slices(
        quarters,
        facility=facility,
        start=start,
        end=end,
        title="DETENTION BY QUARTER",
        label="Billed in the window",
        column="Quarter of",
    )
