"""The detention exports: the money a site's trailers ran up, month by month and quarter by quarter.

They are kept apart from the rest of the exchange exports because detention is the number a site
argues about, and its files are the ones that get reopened months later. Every one of them reads
the same report the table prints, so the spreadsheet cannot disagree with the screen.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.detention_reports import DetentionQuarter
from bayline.domain.exchange import write_csv
from bayline.services.reports_detention import (
    detention_months_report,
    detention_weeks_report,
)
from bayline.store.db import Database

DETENTION_WEEK_HEADERS = (
    "week_start",
    "lines",
    "billable_minutes",
    "total_cents",
)


DETENTION_MONTH_HEADERS = (
    "month_start",
    "lines",
    "billable_minutes",
    "total_cents",
)


def export_detention_months(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> str:
    """Detention billed month by month, as CSV, from the report the table prints.

    The rows come from ``services.reports.detention_months_report``, so a month the table
    shows cannot be missing from the spreadsheet the site closes its books in.
    """

    months = detention_months_report(
        database, facility_id, start=start, end=end, carrier_id=carrier_id
    )
    return write_csv(
        DETENTION_MONTH_HEADERS,
        [
            {
                "month_start": month.month_start.isoformat(),
                "lines": month.lines,
                "billable_minutes": month.billable_minutes,
                "total_cents": month.total_cents,
            }
            for month in months
        ],
    )


def export_detention_weeks(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> str:
    """Detention billed week by week, as CSV, from the report the table prints.

    The rows come from ``services.reports.detention_weeks_report``, so a week the table
    shows cannot be missing from the spreadsheet the site works the numbers in.
    """

    weeks = detention_weeks_report(
        database, facility_id, start=start, end=end, carrier_id=carrier_id
    )
    return write_csv(
        DETENTION_WEEK_HEADERS,
        [
            {
                "week_start": week.week_start.isoformat(),
                "lines": week.lines,
                "billable_minutes": week.billable_minutes,
                "total_cents": week.total_cents,
            }
            for week in weeks
        ],
    )


DETENTION_QUARTER_HEADERS = (
    "quarter_start",
    "lines",
    "billable_minutes",
    "total_cents",
)


def export_detention_quarters(rows: list[DetentionQuarter]) -> str:
    """Detention billed quarter by quarter as CSV, one row per quarter."""

    return write_csv(
        DETENTION_QUARTER_HEADERS,
        [
            {
                "quarter_start": row.quarter_start.isoformat(),
                "lines": row.lines,
                "billable_minutes": row.billable_minutes,
                "total_cents": row.total_cents,
            }
            for row in rows
        ],
    )
