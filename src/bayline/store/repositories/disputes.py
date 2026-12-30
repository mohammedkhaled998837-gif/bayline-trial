"""SQL for disputes."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.disputes import Dispute, DisputeDraft
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row


def _to_dispute(row: sqlite3.Row) -> Dispute:
    resolved_at = row["resolved_at"]
    credit = row["credit_cents"]
    return Dispute(
        id=row["id"],
        invoice_id=row["invoice_id"],
        invoice_line_id=row["invoice_line_id"],
        opened_at=parse_instant(row["opened_at"]),
        reason=row["reason"],
        status=row["status"],
        resolved_at=None if resolved_at is None else parse_instant(resolved_at),
        credit_cents=None if credit is None else int(credit),
        resolution_note=row["resolution_note"],
    )


def insert(database: Database, draft: DisputeDraft, *, moment: datetime) -> Dispute:
    """Store a new dispute in the open state."""

    identifier = new_id("dsp", moment=moment)
    database.execute(
        "INSERT INTO disputes (id, invoice_id, invoice_line_id, opened_at, reason, status, "
        "resolved_at, credit_cents, resolution_note) "
        "VALUES (?, ?, ?, ?, ?, 'open', NULL, NULL, NULL)",
        (
            identifier,
            draft.invoice_id,
            draft.invoice_line_id,
            format_instant(moment),
            draft.reason,
        ),
    )
    return Dispute(
        id=identifier,
        invoice_id=draft.invoice_id,
        invoice_line_id=draft.invoice_line_id,
        opened_at=moment,
        reason=draft.reason,
        status="open",
        resolved_at=None,
        credit_cents=None,
        resolution_note=None,
    )


def get(database: Database, dispute_id: str) -> Dispute:
    """Load one dispute by identifier."""

    row = database.query_one("SELECT * FROM disputes WHERE id = ?", (dispute_id,))
    if row is None:
        raise NotFoundError(f"dispute {dispute_id} does not exist")
    return _to_dispute(row)


def list_for_invoice(database: Database, invoice_id: str) -> list[Dispute]:
    """Every dispute raised against one invoice, oldest first."""

    rows = database.query_all(
        "SELECT * FROM disputes WHERE invoice_id = ? ORDER BY opened_at, id",
        (invoice_id,),
    )
    return [_to_dispute(row) for row in rows]


def list_open(database: Database) -> list[Dispute]:
    """Every dispute still waiting for an answer, oldest first."""

    rows = database.query_all(
        "SELECT * FROM disputes WHERE status = 'open' ORDER BY opened_at, id",
    )
    return [_to_dispute(row) for row in rows]


def save(database: Database, dispute: Dispute) -> Dispute:
    """Persist a resolved dispute."""

    cursor = database.execute(
        "UPDATE disputes SET status = ?, resolved_at = ?, credit_cents = ?, resolution_note = ? "
        "WHERE id = ?",
        (
            dispute.status,
            None if dispute.resolved_at is None else format_instant(dispute.resolved_at),
            dispute.credit_cents,
            dispute.resolution_note,
            dispute.id,
        ),
    )
    require_row(cursor, entity="dispute", identifier=dispute.id)
    return Dispute(
        id=dispute.id,
        invoice_id=dispute.invoice_id,
        invoice_line_id=dispute.invoice_line_id,
        opened_at=dispute.opened_at,
        reason=dispute.reason,
        status=dispute.status,
        resolved_at=dispute.resolved_at,
        credit_cents=dispute.credit_cents,
        resolution_note=dispute.resolution_note,
    )
