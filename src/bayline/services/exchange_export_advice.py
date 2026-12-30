"""The money advice: what a receipt settled, what a carrier paid in, what is falling due.

These three files are the ones a site sends out rather than reads back - a remittance advice
for one cheque, the advice for everything a carrier paid in a window, and the list of bills
falling due - so they live together and apart from the exports that describe the site to
itself.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_instant
from bayline.domain.exchange import write_csv
from bayline.services.payments_receipts import remittance_for, remittances_for_carrier
from bayline.services.reports import due_report
from bayline.store.db import Database

REMITTANCE_HEADERS = (
    "invoice_number",
    "invoice_total_cents",
    "applied_cents",
    "still_owed_cents",
)


DUE_HEADERS = (
    "carrier_id",
    "invoice_id",
    "number",
    "due_at",
    "days_until",
    "outstanding_cents",
)


def export_remittance(database: Database, payment_id: str) -> str:
    """One payment's advice as CSV: the invoice, its total, what this paid, what is left.

    The rows come from ``services.payments.remittance_for``, the same advice the page
    prints, so the file a carrier loads into its ledger and the page it files cannot
    carry different figures for the same cheque.
    """

    advice = remittance_for(database, payment_id)
    return write_csv(
        REMITTANCE_HEADERS,
        [
            {
                "invoice_number": line.number,
                "invoice_total_cents": line.invoice_total_cents,
                "applied_cents": line.applied_cents,
                "still_owed_cents": line.still_owed_cents,
            }
            for line in advice.lines
        ],
    )


CARRIER_REMITTANCE_HEADERS = (
    "received_at",
    "reference",
    "amount_cents",
    "applied_cents",
    "unapplied_cents",
    "invoice_numbers",
)


def export_carrier_remittance(
    database: Database,
    facility_id: str,
    carrier_id: str,
    *,
    after: datetime | None = None,
    before: datetime | None = None,
) -> str:
    """Every cheque one carrier sent in a window, one row each, as CSV.

    The rows come from ``services.payments.remittances_for_carrier``, the reader the
    printed summary and the list both use, so the file a carrier loads into its ledger
    cannot carry figures the page does not show.
    """

    advices = remittances_for_carrier(database, facility_id, carrier_id, after=after, before=before)
    return write_csv(
        CARRIER_REMITTANCE_HEADERS,
        [
            {
                "received_at": format_instant(advice.received_at),
                "reference": advice.reference,
                "amount_cents": advice.amount_cents,
                "applied_cents": advice.applied_cents,
                "unapplied_cents": advice.unapplied_cents,
                "invoice_numbers": ";".join(line.number for line in advice.lines),
            }
            for advice in advices
        ],
    )


def export_due(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    within_days: int,
    carrier_id: str | None = None,
) -> str:
    """The due list as CSV, so the sheet the office calls from is the one it filters.

    The rows are the same rows ``report due`` prints, from the same report, so a
    date added to the screen cannot be missing from the spreadsheet.
    """

    rows = due_report(
        database,
        facility_id,
        as_of=as_of,
        within_days=within_days,
        carrier_id=carrier_id,
    )
    return write_csv(
        DUE_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "invoice_id": row.invoice_id,
                "number": row.number,
                "due_at": format_instant(row.due_at),
                "days_until": row.days_until,
                "outstanding_cents": row.outstanding_cents,
            }
            for row in rows
        ],
    )
