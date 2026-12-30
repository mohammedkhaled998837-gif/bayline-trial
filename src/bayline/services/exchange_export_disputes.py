"""The dispute and reconciliation files: what is contested and what the period settled to."""

from __future__ import annotations

from bayline.clock import format_instant
from bayline.domain.exchange import write_csv
from bayline.domain.reports_money import (
    CarrierReconciliation,
    WeekSlice,
)
from bayline.services.disputes_rollups import OpenDispute

DISPUTE_HEADERS = (
    "invoice_number",
    "carrier_id",
    "carrier_name",
    "opened_at",
    "days_open",
    "contested_cents",
    "reason",
)


def export_open_disputes(disputes: list[OpenDispute]) -> str:
    """The open objections as CSV, row for row with the sheet.

    The rows arrive already worked out by `open_disputes`, so the sheet the office
    prints and the file the carrier's accountant reads cannot disagree about what is
    contested or how long it has been open.
    """

    return write_csv(
        DISPUTE_HEADERS,
        [
            {
                "invoice_number": row.invoice_number,
                "carrier_id": row.carrier_id,
                "carrier_name": row.carrier_name,
                "opened_at": format_instant(row.dispute.opened_at),
                "days_open": row.days_open,
                "contested_cents": row.contested_cents,
                "reason": row.dispute.reason,
            }
            for row in disputes
        ],
    )


RECONCILIATION_HEADERS = (
    "carrier_id",
    "receipts_cents",
    "refunds_cents",
    "net_cents",
    "held_cents",
)


def export_reconciliation(rows: list[CarrierReconciliation]) -> str:
    """One period per carrier as CSV: money in, money back, net and what is still held.

    The rows are the ones the reconciliation table and its page print, so the file a
    bookkeeper checks against the bank statement carries the same figures the office read.
    """

    return write_csv(
        RECONCILIATION_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "receipts_cents": row.receipts_cents,
                "refunds_cents": row.refunds_cents,
                "net_cents": row.net_cents,
                "held_cents": row.held_cents,
            }
            for row in rows
        ],
    )


WEEK_CASH_HEADERS = (
    "week_start",
    "receipts_cents",
    "refunds_cents",
    "net_cents",
    "held_cents",
)


def export_week_cash(rows: list[WeekSlice]) -> str:
    """A site's cash week by week as CSV, starting on the Monday the site works from.

    A week with no movement is left off, exactly as the table and the page leave it off,
    so the file and the screen line up row for row and neither has to be explained away.
    """

    return write_csv(
        WEEK_CASH_HEADERS,
        [
            {
                "week_start": row.week_start.isoformat(),
                "receipts_cents": row.receipts_cents,
                "refunds_cents": row.refunds_cents,
                "net_cents": row.net_cents,
                "held_cents": row.held_cents,
            }
            for row in rows
        ],
    )
