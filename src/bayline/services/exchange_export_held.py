"""The held-money files: what a site is holding, how old the debt is, and what is unapplied.

Three files that answer questions about money that has not settled: the holding, the ageing
of what is owed, and the receipts nobody has applied. They read the same roll-ups the pages
print, and they sit apart from the receipt and refund files because none of them is a
movement.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_instant
from bayline.domain.exchange import write_csv
from bayline.services.payments_receipts import unapplied_receipts
from bayline.services.reports import held_report
from bayline.services.reports_carriers import aging_by_carrier_report, aging_report
from bayline.store.db import Database

HELD_HEADERS = (
    "receipt_id",
    "carrier_id",
    "facility_id",
    "reference",
    "received_at",
    "held_cents",
    "age_days",
    "stale",
)


AGING_HEADERS = (
    "carrier_id",
    "label",
    "invoice_count",
    "total_cents",
    "promised_cents",
)


UNAPPLIED_HEADERS = (
    "receipt_id",
    "carrier_id",
    "invoice_id",
    "reference",
    "received_at",
    "amount_cents",
    "unallocated_cents",
)


def export_held(
    database: Database,
    *,
    as_of: datetime,
    carrier_id: str | None = None,
    facility_id: str | None = None,
) -> str:
    """Money sitting on account, as CSV, from the rows `report held` prints.

    The queue is worked in a spreadsheet and then applied in the tool, so the two have to
    be the same rows: this reads ``held_report`` rather than asking the database again.
    """

    rows = held_report(database, as_of=as_of, carrier_id=carrier_id, facility_id=facility_id)
    return write_csv(
        HELD_HEADERS,
        [
            {
                "receipt_id": row.receipt_id,
                "carrier_id": row.carrier_id,
                "facility_id": row.facility_id,
                "reference": row.reference,
                "received_at": format_instant(row.received_at),
                "held_cents": row.held_cents,
                "age_days": row.age_days,
                "stale": row.stale,
            }
            for row in rows
        ],
    )


def export_aging(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    by_carrier: bool = False,
    carrier_id: str | None = None,
) -> str:
    """Outstanding invoices by age band, as CSV, site-wide or one block per carrier.

    The bands come from the same reports the tables print - ``aging_report`` for the site
    and ``aging_by_carrier_report`` per carrier - so the spreadsheet and the screen cannot
    disagree about how old the money is. The site rows carry an empty carrier column,
    which is how a spreadsheet tells the two views apart.
    """

    rows: list[dict[str, object]] = []
    if by_carrier:
        for carrier in aging_by_carrier_report(
            database, facility_id, as_of=as_of, carrier_id=carrier_id
        ):
            for bucket in carrier.buckets:
                rows.append(
                    {
                        "carrier_id": carrier.carrier_id,
                        "label": bucket.label,
                        "invoice_count": bucket.invoice_count,
                        "total_cents": bucket.total_cents,
                        "promised_cents": bucket.promised_cents,
                    }
                )
    else:
        for bucket in aging_report(database, facility_id, as_of=as_of, carrier_id=carrier_id):
            rows.append(
                {
                    "carrier_id": "",
                    "label": bucket.label,
                    "invoice_count": bucket.invoice_count,
                    "total_cents": bucket.total_cents,
                    "promised_cents": bucket.promised_cents,
                }
            )
    return write_csv(AGING_HEADERS, rows)


def export_unapplied(
    database: Database, *, carrier_id: str | None = None, facility_id: str | None = None
) -> str:
    """Receipts still holding money, as CSV, from the rows `payment unapplied` prints.

    The office works this list in a spreadsheet before it applies anything, so the same
    rows have to leave the tool; reading `unapplied_receipts` is what keeps the file and
    the screen from disagreeing about which cheque is still open.
    """

    holding = unapplied_receipts(database, carrier_id=carrier_id, facility_id=facility_id)
    return write_csv(
        UNAPPLIED_HEADERS,
        [
            {
                "receipt_id": receipt.id,
                "carrier_id": receipt.carrier_id,
                "invoice_id": receipt.invoice_id or "",
                "reference": receipt.reference or "",
                "received_at": format_instant(receipt.received_at),
                "amount_cents": receipt.amount_cents,
                "unallocated_cents": left,
            }
            for receipt, left in holding
        ],
    )
