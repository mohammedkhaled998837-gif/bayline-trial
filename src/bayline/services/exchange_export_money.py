"""The money files: receipts, refunds, credits, money held, aging and what is unapplied.

Each one writes the same rows its report prints, so a carrier's spreadsheet and the page
behind it cannot disagree.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_instant
from bayline.domain.exchange import write_csv
from bayline.domain.payments import Payment, unallocated_cents
from bayline.domain.refunds import Refund
from bayline.services.credits_reports import (
    list_credits,
)
from bayline.store import repositories
from bayline.store.db import Database

RECEIPT_HEADERS = (
    "id",
    "carrier_id",
    "invoice_id",
    "reference",
    "received_at",
    "amount_cents",
    "applied_cents",
    "refunded_cents",
    "unapplied_cents",
)
REFUND_HEADERS = (
    "id",
    "carrier_id",
    "invoice_id",
    "receipt_id",
    "refunded_at",
    "amount_cents",
    "reason",
)
CREDIT_HEADERS = (
    "number",
    "invoice_id",
    "carrier_id",
    "raised_at",
    "amount_cents",
    "tax_cents",
    "reason",
    "reversed_at",
)


def export_receipts(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> str:
    """Money that arrived at a facility in a window, as CSV, with what it settled.

    The four money columns come from the rules that own them - the allocations for
    what was applied, the refunds for what went back, and the one remainder rule for
    what is still held - so the sheet and the screens cannot disagree.
    """

    receipts = [
        receipt
        for receipt in repositories.payments.list_for_facility(database, facility_id)
        if start <= receipt.received_at < end
        and (carrier_id is None or receipt.carrier_id == carrier_id)
    ]
    return write_csv(RECEIPT_HEADERS, [_receipt_row(database, receipt) for receipt in receipts])


def export_refunds(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> str:
    """Money sent back at a facility in a window, as CSV, with the receipt it came from."""

    refunds = [
        refund
        for refund in repositories.refunds.list_for_facility(database, facility_id)
        if start <= refund.refunded_at < end
        and (carrier_id is None or refund.carrier_id == carrier_id)
    ]
    return write_csv(REFUND_HEADERS, [_refund_row(refund) for refund in refunds])


def export_credits(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    raised_after: datetime | None = None,
    raised_before: datetime | None = None,
) -> str:
    """Credit notes at a facility, as CSV, with the day each was agreed.

    The rows come from ``services.credits.list_credits``, the same list the table prints, so
    a note in the window is in the file and a note outside it is in neither. ``raised_at`` is
    the note's own date, which is the column a bookkeeper matches against the month it
    belongs to.
    """

    notes = list_credits(
        database,
        facility_id,
        carrier_id=carrier_id,
        raised_after=raised_after,
        raised_before=raised_before,
    )
    return write_csv(
        CREDIT_HEADERS,
        [
            {
                "number": note.number,
                "invoice_id": note.invoice_id,
                "carrier_id": note.carrier_id,
                "raised_at": format_instant(note.created_at),
                "amount_cents": note.amount_cents,
                "tax_cents": note.tax_cents,
                "reason": note.reason,
                "reversed_at": "" if note.reversed_at is None else format_instant(note.reversed_at),
            }
            for note in notes
        ],
    )


def _receipt_row(database: Database, receipt: Payment) -> dict[str, object]:
    applied = repositories.payment_allocations.allocated_total_cents(database, receipt.id)
    refunded = repositories.refunds.refunded_from_receipt_cents(database, receipt.id)
    return {
        "id": receipt.id,
        "carrier_id": receipt.carrier_id,
        "invoice_id": receipt.invoice_id or "",
        "reference": receipt.reference or "",
        "received_at": format_instant(receipt.received_at),
        "amount_cents": receipt.amount_cents,
        "applied_cents": applied,
        "refunded_cents": refunded,
        "unapplied_cents": unallocated_cents(
            receipt, allocated_cents=applied, refunded_cents=refunded
        ),
    }


def _refund_row(refund: Refund) -> dict[str, object]:
    return {
        "id": refund.id,
        "carrier_id": refund.carrier_id,
        "invoice_id": refund.invoice_id or "",
        "receipt_id": refund.payment_id or "",
        "refunded_at": format_instant(refund.refunded_at),
        "amount_cents": refund.amount_cents,
        "reason": refund.reason,
    }
