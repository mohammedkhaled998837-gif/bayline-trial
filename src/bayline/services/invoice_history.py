"""Load one invoice's money trail and hand it to the domain to order."""

from __future__ import annotations

from bayline.domain.invoice_history import HistoryEntry, invoice_history
from bayline.store import repositories
from bayline.store.db import Database


def history_for_invoice(database: Database, invoice_id: str) -> list[HistoryEntry]:
    """Everything that changed what one invoice owes, oldest first.

    The receipts come in at what each one was applied to this invoice by, because
    a cheque can settle several invoices and only the allocation says how much of
    it belongs here.
    """

    invoice = repositories.invoices.get(database, invoice_id)
    notes = repositories.credit_notes.list_for_invoice(database, invoice_id)
    refunds = repositories.refunds.list_for_invoice(database, invoice_id)
    applied = [
        (receipt.received_at, receipt.reference or receipt.id, amount_cents)
        for receipt in repositories.payments.list_for_invoice(database, invoice_id)
        for amount_cents in [
            repositories.payment_allocations.allocated_between_cents(
                database, receipt.id, invoice_id
            )
        ]
        if amount_cents > 0
    ]
    return invoice_history(
        invoice=invoice,
        notes=notes,
        applied=applied,
        refunds=refunds,
        write_offs=repositories.write_offs.list_for_invoice(database, invoice_id),
    )
