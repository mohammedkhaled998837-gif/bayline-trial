"""The surface every command module works against, in one import.

A command module needs the same handful of things: the run's context, the exit codes, the
store, the money and table formatters, the local clock. Sixty-odd modules were each
re-importing those from five different places, so a change to where one of them lives meant
a sweep of the whole package. They are gathered here once, and the modules import from here.

Nothing is defined in this module: it is the one place that says what a command module is
allowed to reach for, so the answer to "what does a command need?" is one file.
"""

from __future__ import annotations

from bayline.cli.context import Context
from bayline.cli.parsing import local_calendar_day, local_instant, non_negative_int
from bayline.cli.render import moment, money, table, write_json, write_page
from bayline.cli.writing import write_new
from bayline.domain.days import day_text
from bayline.errors import (
    ConflictError,
    ExitStatus,
    NotFoundError,
    ValidationError,
    validation_failure,
)
from bayline.services.clock import utc_now
from bayline.store import repositories

__all__ = [
    "ConflictError",
    "Context",
    "ExitStatus",
    "NotFoundError",
    "ValidationError",
    "day_text",
    "local_calendar_day",
    "local_instant",
    "moment",
    "money",
    "non_negative_int",
    "repositories",
    "table",
    "utc_now",
    "validation_failure",
    "write_json",
    "write_new",
    "write_page",
]
