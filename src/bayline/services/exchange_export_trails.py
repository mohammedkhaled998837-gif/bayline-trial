"""The trail exports: one invoice's history, and the refunds against an account.

Both answer a carrier who is checking a document rather than reading a report, so they print
the rows the screens print, from the same readers, and hand back a file.
"""

from __future__ import annotations

from bayline.clock import format_instant
from bayline.domain.exchange import write_csv
from bayline.services.invoice_history import history_for_invoice
from bayline.services.refunds import refunds_for_invoice
from bayline.store import repositories
from bayline.store.db import Database

INVOICE_HISTORY_HEADERS = (
    "occurred_at",
    "kind",
    "reference",
    "amount_cents",
    "balance_cents",
)

REFUND_LIST_HEADERS = (
    "refunded_at",
    "amount_cents",
    "reason",
    "invoice_id",
    "payment_id",
)


def export_invoice_history(database: Database, invoice_id: str) -> str:
    """One invoice's trail as CSV: every movement, and the balance it left.

    The rows come from ``services.invoice_history.history_for_invoice``, the reader the table
    and the page use, so the file a carrier is sent cannot carry a balance the page does not
    show. It is the answer to a dispute: what changed the bill, and when.
    """

    repositories.invoices.get(database, invoice_id)
    return write_csv(
        INVOICE_HISTORY_HEADERS,
        [
            {
                "occurred_at": format_instant(entry.occurred_at),
                "kind": entry.kind,
                "reference": entry.reference,
                "amount_cents": entry.amount_cents,
                "balance_cents": entry.balance_cents,
            }
            for entry in history_for_invoice(database, invoice_id)
        ],
    )


def export_refund_list(
    database: Database, *, invoice_id: str | None = None, payment_id: str | None = None
) -> str:
    """The refunds against one invoice or one receipt, as CSV.

    The rows are the ones ``refund list`` prints, read through the same two readers, so the
    file a carrier is sent cannot name a refund the screen does not show.
    """

    if payment_id is not None:
        refunds = repositories.refunds.list_for_payment(database, payment_id)
    elif invoice_id is not None:
        refunds = refunds_for_invoice(database, invoice_id)
    else:
        refunds = []
    return write_csv(
        REFUND_LIST_HEADERS,
        [
            {
                "refunded_at": format_instant(refund.refunded_at),
                "amount_cents": refund.amount_cents,
                "reason": refund.reason,
                "invoice_id": refund.invoice_id or "",
                "payment_id": refund.payment_id or "",
            }
            for refund in refunds
        ],
    )
