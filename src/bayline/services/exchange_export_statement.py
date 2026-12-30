"""The carrier-facing files: a statement, its cuts, and the trail behind one receipt.

These three are the documents a carrier is sent or asks for, so they sit together here and the
register exports stay in `exchange_export.py`.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_instant
from bayline.domain.exchange import write_csv
from bayline.domain.statements_periods import (
    StatementMonth,
    StatementWeek,
)
from bayline.services.payments_receipts import (
    trail_for_receipt,
)
from bayline.services.statements import carrier_statement
from bayline.store.db import Database

STATEMENT_HEADERS = (
    "carrier_id",
    "occurred_at",
    "kind",
    "reference",
    "invoice_id",
    "amount_cents",
    "balance_cents",
)


def export_statement(database: Database, carrier_id: str, *, start: datetime, end: datetime) -> str:
    """One carrier's account over a period as CSV, one row per movement.

    The rows are the statement's own lines, so a sheet built from this file and the
    page the carrier was sent cannot disagree about a single movement or a balance.
    """

    statement = carrier_statement(database, carrier_id, start=start, end=end)
    return write_csv(
        STATEMENT_HEADERS,
        [
            {
                "carrier_id": statement.carrier_id,
                "occurred_at": format_instant(line.occurred_at),
                "kind": line.kind,
                "reference": line.reference,
                "invoice_id": line.invoice_id,
                "amount_cents": line.amount_cents,
                "balance_cents": line.balance_cents,
            }
            for line in statement.lines
        ],
    )


STATEMENT_CUT_HEADERS = (
    "period_start",
    "opening_balance_cents",
    "billed_cents",
    "credited_cents",
    "paid_cents",
    "refunded_cents",
    "net_cents",
    "closing_balance_cents",
)


def export_statement_cut(rows: list[StatementWeek] | list[StatementMonth]) -> str:
    """A statement cut into weeks or months as CSV, one row per period.

    Both cuts answer to the same field names, so one writer serves the weekly and the
    monthly view and the file cannot drift from the table it was printed beside: the
    opening balance of a period is the closing balance of the one before it.
    """

    return write_csv(
        STATEMENT_CUT_HEADERS,
        [
            {
                "period_start": row.period_start.isoformat(),
                "opening_balance_cents": row.opening_balance_cents,
                "billed_cents": row.billed_cents,
                "credited_cents": row.credited_cents,
                "paid_cents": row.paid_cents,
                "refunded_cents": row.refunded_cents,
                "net_cents": row.net_cents,
                "closing_balance_cents": row.closing_balance_cents,
            }
            for row in rows
        ],
    )


RECEIPT_TRAIL_HEADERS = (
    "receipt_id",
    "occurred_at",
    "kind",
    "reference",
    "amount_cents",
    "held_cents",
)


def export_receipt_trail(database: Database, payment_id: str) -> str:
    """One receipt's trail as CSV, row for row with the page.

    A carrier's accountant imports it into the sheet it keeps for that cheque, so the
    file is the same walk the page prints: received, applied, sent back, and what was
    held after each step.
    """

    entries = trail_for_receipt(database, payment_id)
    return write_csv(
        RECEIPT_TRAIL_HEADERS,
        [
            {
                "receipt_id": payment_id,
                "occurred_at": format_instant(entry.occurred_at),
                "kind": entry.kind,
                "reference": entry.reference,
                "amount_cents": entry.amount_cents,
                "held_cents": entry.held_cents,
            }
            for entry in entries
        ],
    )
