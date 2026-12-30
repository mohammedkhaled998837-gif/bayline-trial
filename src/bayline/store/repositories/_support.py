"""Small helpers shared by the repositories."""

from __future__ import annotations

import sqlite3

from bayline.errors import NotFoundError
from bayline.store.db import Database


def require_row(cursor: sqlite3.Cursor, *, entity: str, identifier: str) -> None:
    """Refuse a save that matched no row, naming the record that vanished."""

    if cursor.rowcount == 0:
        raise NotFoundError(f"{entity} {identifier} does not exist")


SETTLEMENT_TABLES = frozenset({"credit_notes", "payments"})


def sum_for_invoice(database: Database, table: str, invoice_id: str) -> int:
    """Total the money applied to one invoice by credit notes or by receipts.

    The table name comes from a closed set rather than from a caller, so nothing
    that reaches here can shape the SQL.
    """

    _require_settlement_table(table)
    statement = (
        # The table comes from a closed set checked just above; the value is bound.
        f"SELECT COALESCE(SUM(amount_cents), 0) AS total FROM {table} WHERE invoice_id = ?"
    )
    row = database.query_one(statement, (invoice_id,))
    return 0 if row is None else int(row["total"])


def rows_where(
    database: Database, table: str, column: str, value: str, *, order: str
) -> list[sqlite3.Row]:
    """Read a money table filtered on one indexed column.

    Both the table and the column come from closed sets, so the query shape is
    fixed and only the bound value varies.
    """

    _require_settlement_table(table)
    if column not in {"invoice_id", "facility_id"}:
        raise ValueError(f"{column} is not a filterable column")
    if order not in {"received_at, id", "created_at, number"}:
        raise ValueError(f"{order} is not a known order")
    # Table, column and order are checked against closed sets above; the value is bound.
    return database.query_all(
        f"SELECT * FROM {table} WHERE {column} = ? ORDER BY {order}",
        (value,),
    )


def _require_settlement_table(table: str) -> None:
    """Refuse any table name that is not one of the two money tables."""

    if table not in SETTLEMENT_TABLES:
        raise ValueError(f"{table} is not a settlement table")
