"""SQL for invoices and their lines."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.invoicing import Invoice, InvoiceLine, InvoiceLineDraft
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row
from bayline.store.repositories.invoice_lines import insert_line, lines_by_invoice


def _to_invoice(row: sqlite3.Row, lines: tuple[InvoiceLine, ...]) -> Invoice:
    issued_at = row["issued_at"]
    due_at = row["due_at"]
    return Invoice(
        id=row["id"],
        facility_id=row["facility_id"],
        carrier_id=row["carrier_id"],
        number=row["number"],
        period_start=parse_instant(row["period_start"]),
        period_end=parse_instant(row["period_end"]),
        status=row["status"],
        issued_at=None if issued_at is None else parse_instant(issued_at),
        due_at=None if due_at is None else parse_instant(due_at),
        subtotal_cents=int(row["subtotal_cents"]),
        tax_cents=int(row["tax_cents"]),
        total_cents=int(row["total_cents"]),
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
        lines=lines,
        paid_at=None if row["paid_at"] is None else parse_instant(row["paid_at"]),
    )


def insert(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    number: str,
    period_start: datetime,
    period_end: datetime,
    subtotal_cents: int,
    tax_cents: int,
    total_cents: int,
    lines: tuple[InvoiceLineDraft, ...],
    moment: datetime,
) -> Invoice:
    """Store an invoice and its lines together."""

    identifier = new_id("inv", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO invoices (id, facility_id, carrier_id, number, period_start, period_end, "
        "status, issued_at, due_at, subtotal_cents, tax_cents, total_cents, created_at, "
        "updated_at) VALUES (?, ?, ?, ?, ?, ?, 'draft', NULL, NULL, ?, ?, ?, ?, ?)",
        (
            identifier,
            facility_id,
            carrier_id,
            number,
            format_instant(period_start),
            format_instant(period_end),
            subtotal_cents,
            tax_cents,
            total_cents,
            stamp,
            stamp,
        ),
    )
    stored = [
        insert_line(database, identifier, line, position=position, moment=moment)
        for position, line in enumerate(lines, start=1)
    ]
    return Invoice(
        id=identifier,
        facility_id=facility_id,
        carrier_id=carrier_id,
        number=number,
        period_start=period_start,
        period_end=period_end,
        status="draft",
        issued_at=None,
        due_at=None,
        subtotal_cents=subtotal_cents,
        tax_cents=tax_cents,
        total_cents=total_cents,
        created_at=moment,
        updated_at=moment,
        lines=tuple(stored),
    )


def get(database: Database, invoice_id: str) -> Invoice:
    """Load one invoice with its lines."""

    row = database.query_one("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
    if row is None:
        raise NotFoundError(f"invoice {invoice_id} does not exist")
    lines = lines_by_invoice(database, [invoice_id]).get(invoice_id, ())
    return _to_invoice(row, lines)


def list_for_carrier(
    database: Database, carrier_id: str, *, status: str | None = None
) -> list[Invoice]:
    """Every invoice for one carrier, newest period first."""

    rows = database.query_all(
        "SELECT * FROM invoices WHERE carrier_id = ? AND (? IS NULL OR status = ?) "
        "ORDER BY period_start DESC",
        (carrier_id, status, status),
    )
    lines = lines_by_invoice(database, [row["id"] for row in rows])
    return [_to_invoice(row, lines.get(row["id"], ())) for row in rows]


def list_issued(database: Database) -> list[Invoice]:
    """Every issued invoice on the site, newest period first."""

    rows = database.query_all(
        "SELECT * FROM invoices WHERE status = 'issued' ORDER BY period_start DESC, number"
    )
    lines = lines_by_invoice(database, [row["id"] for row in rows])
    return [_to_invoice(row, lines.get(row["id"], ())) for row in rows]


def list_for_facility(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    status: str | None = None,
) -> list[Invoice]:
    """Invoices at a facility, newest period first."""

    clauses = ["facility_id = ?"]
    parameters: list[object] = [facility_id]
    if carrier_id is not None:
        clauses.append("carrier_id = ?")
        parameters.append(carrier_id)
    if status is not None:
        clauses.append("status = ?")
        parameters.append(status)
    rows = database.query_all(
        # Only the '?' placeholders are assembled here; every value is bound.
        "SELECT * FROM invoices WHERE "
        + " AND ".join(clauses)
        + " ORDER BY period_start DESC, number",
        parameters,
    )
    lines = lines_by_invoice(database, [row["id"] for row in rows])
    return [_to_invoice(row, lines.get(row["id"], ())) for row in rows]


def next_sequence(database: Database, facility_id: str, year: int) -> int:
    """The next invoice number for a facility in one calendar year."""

    row = database.query_one(
        "SELECT COUNT(*) AS used FROM invoices WHERE facility_id = ? AND number LIKE ?",
        (facility_id, f"%-{year}-%"),
    )
    return int(row["used"]) + 1 if row is not None else 1


def save(database: Database, invoice: Invoice, *, moment: datetime) -> Invoice:
    """Persist an invoice's status and issue dates."""

    cursor = database.execute(
        "UPDATE invoices SET status = ?, issued_at = ?, due_at = ?, paid_at = ?, updated_at = ? "
        "WHERE id = ?",
        (
            invoice.status,
            None if invoice.issued_at is None else format_instant(invoice.issued_at),
            None if invoice.due_at is None else format_instant(invoice.due_at),
            None if invoice.paid_at is None else format_instant(invoice.paid_at),
            format_instant(moment),
            invoice.id,
        ),
    )
    require_row(cursor, entity="invoice", identifier=invoice.id)
    return Invoice(
        id=invoice.id,
        facility_id=invoice.facility_id,
        carrier_id=invoice.carrier_id,
        number=invoice.number,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        status=invoice.status,
        issued_at=invoice.issued_at,
        due_at=invoice.due_at,
        subtotal_cents=invoice.subtotal_cents,
        tax_cents=invoice.tax_cents,
        total_cents=invoice.total_cents,
        created_at=invoice.created_at,
        updated_at=moment,
        lines=invoice.lines,
        paid_at=invoice.paid_at,
    )
