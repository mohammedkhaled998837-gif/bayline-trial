"""Invoice line rows: the itemised half of an invoice.

An invoice header and its lines are two tables, and they move for different
reasons - a dispute appends a line and rewrites the totals, while the header
only changes status. This module owns the line table; `repositories.invoices`
owns the header.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

from bayline.clock import format_instant
from bayline.domain.ids import new_id
from bayline.domain.invoicing import InvoiceLine, InvoiceLineDraft
from bayline.store.db import Database


def to_line(row: sqlite3.Row) -> InvoiceLine:
    """One stored line row as the domain sees it."""

    return InvoiceLine(
        id=row["id"],
        invoice_id=row["invoice_id"],
        appointment_id=row["appointment_id"],
        kind=row["kind"],
        description=row["description"],
        quantity_minutes=int(row["quantity_minutes"]),
        unit_rate_cents=int(row["unit_rate_cents"]),
        amount_cents=int(row["amount_cents"]),
        position=int(row["position"]),
    )


def lines_by_invoice(
    database: Database, invoice_ids: list[str]
) -> dict[str, tuple[InvoiceLine, ...]]:
    """Load every line for the given invoices in one query."""

    if not invoice_ids:
        return {}
    placeholders = ",".join("?" for _ in invoice_ids)
    rows = database.query_all(
        # Only the '?' placeholders are assembled here; every value is bound.
        "SELECT * FROM invoice_lines WHERE invoice_id IN ("
        + placeholders
        + ") ORDER BY invoice_id, position",
        invoice_ids,
    )
    grouped: dict[str, list[InvoiceLine]] = defaultdict(list)
    for row in rows:
        grouped[row["invoice_id"]].append(to_line(row))
    return {invoice_id: tuple(lines) for invoice_id, lines in grouped.items()}


def insert_line(
    database: Database,
    invoice_id: str,
    line: InvoiceLineDraft,
    *,
    position: int,
    moment: datetime,
) -> InvoiceLine:
    """Write one invoice line and return the row as the domain sees it."""

    line_id = new_id("inl", moment=moment)
    database.execute(
        "INSERT INTO invoice_lines (id, invoice_id, appointment_id, kind, description, "
        "quantity_minutes, unit_rate_cents, amount_cents, position) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            line_id,
            invoice_id,
            line.appointment_id,
            line.kind,
            line.description,
            line.quantity_minutes,
            line.unit_rate_cents,
            line.amount_cents,
            position,
        ),
    )
    return InvoiceLine(
        id=line_id,
        invoice_id=invoice_id,
        appointment_id=line.appointment_id,
        kind=line.kind,
        description=line.description,
        quantity_minutes=line.quantity_minutes,
        unit_rate_cents=line.unit_rate_cents,
        amount_cents=line.amount_cents,
        position=position,
    )


def append_line(
    database: Database, invoice_id: str, line: InvoiceLineDraft, *, position: int
) -> InvoiceLine:
    """Append one line to an existing invoice."""

    return insert_line(
        database,
        invoice_id,
        line,
        position=position,
        moment=datetime.now(tz=timezone.utc),
    )


def next_line_position(database: Database, invoice_id: str) -> int:
    """The position the next line on an invoice should take."""

    row = database.query_one(
        "SELECT COALESCE(MAX(position), 0) AS last FROM invoice_lines WHERE invoice_id = ?",
        (invoice_id,),
    )
    return int(row["last"]) + 1 if row is not None else 1


def update_totals(
    database: Database,
    invoice_id: str,
    *,
    subtotal_cents: int,
    tax_cents: int,
    total_cents: int,
    moment: datetime,
) -> None:
    """Rewrite an invoice's totals after its lines changed."""

    database.execute(
        "UPDATE invoices SET subtotal_cents = ?, tax_cents = ?, total_cents = ?, updated_at = ? "
        "WHERE id = ?",
        (subtotal_cents, tax_cents, total_cents, format_instant(moment), invoice_id),
    )
