"""SQL for the moves a carrier's credit limit has been through."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.carrier_limits import LimitChange
from bayline.domain.ids import new_id
from bayline.store.db import Database


def _to_change(row: sqlite3.Row) -> LimitChange:
    return LimitChange(
        id=row["id"],
        carrier_id=row["carrier_id"],
        previous_cents=int(row["previous_cents"]),
        new_cents=int(row["new_cents"]),
        changed_at=parse_instant(row["changed_at"]),
    )


def insert(
    database: Database,
    carrier_id: str,
    *,
    previous_cents: int,
    new_cents: int,
    moment: datetime,
) -> LimitChange:
    """Store one move and return it as it was written."""

    identifier = new_id("clc", moment=moment)
    database.execute(
        "INSERT INTO carrier_credit_limit_changes "
        "(id, carrier_id, previous_cents, new_cents, changed_at) VALUES (?, ?, ?, ?, ?)",
        (identifier, carrier_id, previous_cents, new_cents, format_instant(moment)),
    )
    return LimitChange(
        id=identifier,
        carrier_id=carrier_id,
        previous_cents=previous_cents,
        new_cents=new_cents,
        changed_at=moment,
    )


def list_in_window(database: Database, start: datetime, end: datetime) -> list[LimitChange]:
    """Every move made in ``[start, end)``, oldest first."""

    rows = database.query_all(
        "SELECT * FROM carrier_credit_limit_changes WHERE changed_at >= ? AND changed_at < ? "
        "ORDER BY changed_at, rowid",
        (format_instant(start), format_instant(end)),
    )
    return [_to_change(row) for row in rows]


def limit_in_force(database: Database, carrier_id: str, *, as_of: datetime) -> int | None:
    """The ceiling the account carried at a moment, or ``None`` when the history cannot say.

    A move recorded after the moment did not decide anything then, so the figure in force is
    the last move made on or before it. An account with no move at all is one the history
    cannot speak for - the ceiling may predate the record - and the caller keeps the figure it
    already has rather than reading that as no limit.
    """

    row = database.query_one(
        "SELECT new_cents FROM carrier_credit_limit_changes "
        "WHERE carrier_id = ? AND changed_at <= ? ORDER BY changed_at DESC, rowid DESC LIMIT 1",
        (carrier_id, format_instant(as_of)),
    )
    if row is None:
        return None
    return int(row["new_cents"])


def list_for_carrier(database: Database, carrier_id: str) -> list[LimitChange]:
    """Every move on one account, newest first, which is the order a review reads them in.

    Two moves can land in the same instant when an operator corrects a limit straight away, so
    the row's insertion order breaks the tie: the later write is the later decision.
    """

    rows = database.query_all(
        "SELECT * FROM carrier_credit_limit_changes WHERE carrier_id = ? "
        "ORDER BY changed_at DESC, rowid DESC",
        (carrier_id,),
    )
    return [_to_change(row) for row in rows]
