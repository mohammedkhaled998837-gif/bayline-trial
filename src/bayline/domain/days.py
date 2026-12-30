"""The calendar day an instant falls on, read in a clock rather than in UTC.

Every date a person reads - a contract that starts today, an invoice due on Friday, a
receipt printed this morning - belongs to the site's own calendar. A stored instant is UTC,
so its own date is only the right answer for a site that happens to run on UTC: an hour
after midnight in Cairo is still the evening before in UTC, and the contract reads as
starting a day early.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo


def day_of(moment: datetime, zone: str) -> date:
    """The day ``moment`` falls on in ``zone``."""

    return moment.astimezone(ZoneInfo(zone)).date()


def day_text(moment: datetime, zone: str) -> str:
    """The day ``moment`` falls on in ``zone``, as a table or a page prints it."""

    return day_of(moment, zone).isoformat()
