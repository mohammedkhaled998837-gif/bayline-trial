"""Argument converters shared by the command modules.

Every converter raises a :class:`ValidationError`, so a bad argument produces
the same typed failure and exit status as a bad value deeper in the domain.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from bayline.cli.context import Context
from bayline.clock import parse_instant, parse_local_instant
from bayline.domain.validation import require_int
from bayline.errors import validation_failure
from bayline.money import parse_cents


def instant(text: str, *, zone: str | None = None) -> datetime:
    """Parse an instant, treating a value without an offset as local to ``zone``."""

    if zone is None:
        return parse_instant(text)
    return parse_local_instant(text, zone)


def local_instant(context: Context, text: str) -> datetime:
    """Read an instant argument in the zone the operator asked for."""

    return instant(text, zone=context.zone)


def local_calendar_day(context: Context, text: str) -> date:
    """Read a calendar day in the zone the command works in.

    A bare day is that day. A full instant is read in the site's zone and then taken
    as the day it falls on there, so midnight in Cairo is the first of June and not
    the last of May.
    """

    if "T" not in text and " " not in text:
        return local_day(text)
    return instant(text, zone=context.zone).astimezone(ZoneInfo(context.zone)).date()


def local_day(text: str) -> date:
    """Parse a calendar day written as ``YYYY-MM-DD``."""

    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise validation_failure("date", "must be a calendar day written as YYYY-MM-DD") from exc


def cents(text: str) -> int:
    """Parse a money argument into integer cents."""

    return parse_cents(text)


def positive_int(text: str) -> int:
    """Parse an integer that must be at least 1."""

    try:
        value = int(text)
    except ValueError as exc:
        raise validation_failure("value", "must be an integer") from exc
    return require_int(value, "value", minimum=1)


def non_negative_int(text: str) -> int:
    """Parse an integer that must not be negative."""

    try:
        value = int(text)
    except ValueError as exc:
        raise validation_failure("value", "must be an integer") from exc
    return require_int(value, "value", minimum=0)
