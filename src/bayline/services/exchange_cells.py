"""Reading spreadsheet cells, and applying one row at a time.

An import is typed by a person, so every cell has to be read with a rule: a date
means the site's own clock, a blank means no, a whole number is refused by the
name of its column. These helpers are shared by every import command, and
`apply_rows` is what keeps one bad line from losing the good ones around it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from bayline.clock import parse_instant
from bayline.domain.exchange import RowError
from bayline.errors import BaylineError, validation_failure
from bayline.store.db import Database


def instant(text: str, zone: str) -> datetime:
    """An instant from a spreadsheet cell.

    A rate sheet is typed by a person, so the usual cell is a date and sometimes
    a wall-clock time with no offset on it. Both mean the site's own clock, not
    UTC: a contract that starts on the first of the month starts when that day
    starts where the site is. A cell that does carry an offset is taken at its
    word.
    """

    stripped = text.strip()
    clock = stripped[11:] if "T" in stripped else ""
    if clock.endswith("Z") or "+" in clock or "-" in clock:
        return parse_instant(stripped)
    try:
        wall_clock = datetime.fromisoformat(stripped)
    except ValueError as exc:
        raise validation_failure("date", f"{text!r} is not a date or a timestamp") from exc
    return wall_clock.replace(tzinfo=ZoneInfo(zone)).astimezone(timezone.utc)


def flag(text: str) -> bool:
    """A yes/no cell from a spreadsheet: blank, 0, no and false all mean no."""

    return text.strip().lower() in {"1", "yes", "true", "y"}


def count(text: str, field: str) -> int:
    """A whole number read from a CSV cell, refused with the field's own name."""

    try:
        return int(text.strip())
    except ValueError as exc:
        raise validation_failure(field, f"{text!r} is not a whole number") from exc


def apply_rows(
    database: Database, rows: list[dict[str, str]], apply: Callable[[dict[str, str]], object]
) -> tuple[int, tuple[RowError, ...]]:
    """Apply one row at a time, keeping the accepted rows and the refused reasons.

    Each row gets its own transaction, so a refusal undoes only that row and the
    report can say which line number failed and why.
    """

    accepted = 0
    errors: list[RowError] = []
    for number, row in enumerate(rows, start=2):
        try:
            with database.transaction():
                apply(row)
            accepted += 1
        except BaylineError as error:
            errors.append(RowError(row_number=number, message=str(error)))
    return accepted, tuple(errors)
