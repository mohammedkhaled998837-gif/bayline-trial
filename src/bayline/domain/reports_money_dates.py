"""The first day of the month, quarter or week a movement belongs to, in a site's clock.

Every cut of the cash and aging reports starts from one of these, so a month means the
same thing in all of them and a quarter is three of those months rather than a fourth
grouping rule.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def month_start_of(moment: datetime, zone: str) -> date:
    """The first day of the month a movement belongs to, in the site's clock."""

    local = moment.astimezone(ZoneInfo(zone))
    return local.date().replace(day=1)


def quarter_start_of(moment: datetime, zone: str) -> date:
    """The first day of the calendar quarter a movement belongs to, in the site's clock.

    A quarter is three calendar months, so its first day is the first of the month whose number
    is one past a multiple of three: January, April, July and October. Nothing else about the
    grouping changes, which is why the quarter cut can be the month loop with another start.
    """

    first = month_start_of(moment, zone)
    return first.replace(month=((first.month - 1) // 3) * 3 + 1)


def week_start_of(moment: datetime, zone: str) -> date:
    """The Monday of the week a movement belongs to, in the site's clock."""

    local = moment.astimezone(ZoneInfo(zone))
    return local.date() - timedelta(days=local.weekday())
