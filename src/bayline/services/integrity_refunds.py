"""The refund and credit side of the money check.

Each rule asks one question of the stored rows: does a refund point at money that came in,
does a credit sit on an invoice that was voided, does a refund come from another carrier's
account. They report rather than repair, and the figures they compare are the ones the
reports print.
"""

from __future__ import annotations

from bayline.clock import parse_instant
from bayline.services.integrity_codes import (
    CREDIT_AFTER_VOID,
    REFUND_FROM_ANOTHER_ACCOUNT,
    REFUND_OVER_RECEIVED,
    REFUND_WITHOUT_A_SOURCE,
)
from bayline.services.integrity_types import MoneyProblem
from bayline.store import repositories
from bayline.store.db import Database


def _credits_after_void(database: Database) -> list[MoneyProblem]:
    """A credit note written after the bill it reduces was taken back.

    A void is final, and `credit add` refuses an invoice that is not issued, so no
    command writes this row. It is the shape a backfill leaves: the note lands on a bill
    that no longer exists and nothing on any screen asks about it. The void's moment is
    read from the audit trail, because that is the only place the time of the void is
    kept once the invoice row has moved on.
    """

    rows = database.query_all(
        "SELECT c.id, c.invoice_id, c.created_at, v.voided_at FROM credit_notes c "
        "JOIN (SELECT entity_id, MAX(occurred_at) AS voided_at FROM audit_log "
        "WHERE action = 'invoice.void' GROUP BY entity_id) v ON v.entity_id = c.invoice_id"
    )
    problems: list[MoneyProblem] = []
    for row in rows:
        if parse_instant(row["created_at"]) <= parse_instant(row["voided_at"]):
            continue
        problems.append(
            MoneyProblem(
                code=CREDIT_AFTER_VOID,
                subject=row["id"],
                detail=(
                    f"credit note {row['id']} is dated {row['created_at']}, after invoice "
                    f"{row['invoice_id']} was voided on {row['voided_at']}"
                ),
            )
        )
    return problems


def _refunds_without_a_source(database: Database) -> list[MoneyProblem]:
    """Money sent back that names neither the bill nor the receipt it came from.

    A refund either reopens an invoice or returns part of a receipt, and the command asks
    for one of the two. A row with neither is money out of the site with nothing behind
    it: no invoice to credit, no receipt to reduce, and no screen that can show where it
    came from.
    """

    rows = database.query_all(
        "SELECT id, facility_id, amount_cents FROM refunds "
        "WHERE invoice_id IS NULL AND payment_id IS NULL"
    )
    return [
        MoneyProblem(
            code=REFUND_WITHOUT_A_SOURCE,
            subject=row["id"],
            detail=(
                f"refund {row['id']} of {row['amount_cents']} cents at {row['facility_id']} "
                "names neither an invoice nor a receipt"
            ),
        )
        for row in rows
    ]


def _refunds_from_another_account(database: Database) -> list[MoneyProblem]:
    """A refund drawn from a receipt that belongs to another carrier or another site.

    `refund create --payment` takes the carrier and the facility from the receipt, so the
    two always agree when a command writes the row. A backfill that fills them in by hand
    can send one account's money back under another account's name, which reads as a
    refund on a statement that never received the cheque.
    """

    rows = database.query_all(
        "SELECT r.id, r.carrier_id, r.facility_id, p.carrier_id AS receipt_carrier, "
        "p.facility_id AS receipt_facility FROM refunds r "
        "JOIN payments p ON p.id = r.payment_id"
    )
    problems: list[MoneyProblem] = []
    for row in rows:
        wrong = []
        if row["carrier_id"] != row["receipt_carrier"]:
            wrong.append(
                f"carrier {row['carrier_id']} against a receipt of {row['receipt_carrier']}"
            )
        if row["facility_id"] != row["receipt_facility"]:
            wrong.append(
                f"site {row['facility_id']} against a receipt of {row['receipt_facility']}"
            )
        if not wrong:
            continue
        problems.append(
            MoneyProblem(
                code=REFUND_FROM_ANOTHER_ACCOUNT,
                subject=row["id"],
                detail=f"refund {row['id']} is booked under " + " and ".join(wrong),
            )
        )
    return problems


def _refunds_beyond_receipts(database: Database) -> list[MoneyProblem]:
    """Money sent back that never arrived: a refund bigger than the receipts."""

    rows = database.query_all(
        "SELECT DISTINCT invoice_id FROM refunds WHERE invoice_id IS NOT NULL"
    )
    problems: list[MoneyProblem] = []
    for row in rows:
        refunded = repositories.refunds.refunded_total_cents(database, row["invoice_id"])
        received = repositories.payments.paid_total_cents(database, row["invoice_id"])
        if refunded > received:
            invoice = repositories.invoices.get(database, row["invoice_id"])
            problems.append(
                MoneyProblem(
                    code=REFUND_OVER_RECEIVED,
                    subject=invoice.id,
                    detail=(
                        f"{refunded} cents refunded against {received} cents received "
                        f"on invoice {invoice.number}"
                    ),
                )
            )
    return problems
