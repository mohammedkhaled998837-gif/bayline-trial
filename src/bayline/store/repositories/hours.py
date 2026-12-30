"""SQL for facility opening windows."""

from __future__ import annotations

import sqlite3

from bayline.domain.hours import DailyWindow
from bayline.store.db import Database


def _to_window(row: sqlite3.Row) -> DailyWindow:
    return DailyWindow(
        weekday=int(row["weekday"]),
        opens_minute=int(row["opens_minute"]),
        closes_minute=int(row["closes_minute"]),
    )


def list_for_facility(database: Database, facility_id: str) -> tuple[DailyWindow, ...]:
    """Every configured opening window for one facility, in weekday order."""

    rows = database.query_all(
        "SELECT weekday, opens_minute, closes_minute FROM facility_opening_windows "
        "WHERE facility_id = ? ORDER BY weekday, position",
        (facility_id,),
    )
    return tuple(_to_window(row) for row in rows)


def replace_all(database: Database, facility_id: str, windows: tuple[DailyWindow, ...]) -> None:
    """Replace the facility's windows in one transaction boundary."""

    database.execute("DELETE FROM facility_opening_windows WHERE facility_id = ?", (facility_id,))
    positions: dict[int, int] = {}
    for window in windows:
        position = positions.get(window.weekday, 0) + 1
        positions[window.weekday] = position
        database.execute(
            "INSERT INTO facility_opening_windows "
            "(facility_id, weekday, position, opens_minute, closes_minute) "
            "VALUES (?, ?, ?, ?, ?)",
            (facility_id, window.weekday, position, window.opens_minute, window.closes_minute),
        )
