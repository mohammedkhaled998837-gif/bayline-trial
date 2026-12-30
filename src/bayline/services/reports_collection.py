"""Collection speed as a service: which paid invoices to read, and how to write them out.

The arithmetic lives in ``domain.reports_collection``; this module decides which invoices a
period covers and turns the result into the rows a CSV or a page needs.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.reports_collection import (
    Collection,
    CollectionMonth,
    PaidInvoice,
    collection,
    collection_months,
    collection_quarters,
    paid_between,
)
from bayline.store import repositories
from bayline.store.db import Database


def collection_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> Collection:
    """How fast the carriers paid, for every invoice paid inside ``[start, end)``.

    The window is read off the payment date, not the invoice's period: a site asking how
    last quarter went wants the money that landed in it, whatever period it billed.
    """

    invoices = repositories.invoices.list_for_facility(database, facility_id, carrier_id=carrier_id)
    rows = paid_between(
        [
            (
                invoice.id,
                invoice.carrier_id,
                invoice.number,
                invoice.issued_at,
                invoice.paid_at,
                invoice.total_cents,
            )
            for invoice in invoices
        ],
        start=start,
        end=end,
    )
    return collection(rows)


def collection_csv(found: Collection) -> str:
    """The paid invoices behind the figures, one row each, oldest payment first."""

    lines = ["number,carrier,invoice_id,issued_at,paid_at,days,total_cents"]
    for row in found.rows:
        lines.append(
            ",".join(
                (
                    row.number,
                    row.carrier_id,
                    row.invoice_id,
                    row.issued_at.isoformat(),
                    row.paid_at.isoformat(),
                    f"{row.days_to_pay:.2f}",
                    str(row.total_cents),
                )
            )
        )
    return "\n".join(lines) + "\n"


def paid_rows(found: Collection) -> list[PaidInvoice]:
    """The rows, named so a caller does not reach into the collection twice."""

    return list(found.rows)


def collection_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CollectionMonth]:
    """The same payments as ``collection_report``, cut by the month the money landed in."""

    facility = repositories.facilities.get(database, facility_id)
    found = collection_report(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    return collection_months(list(found.rows), zone=facility.timezone)


def collection_quarters_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CollectionMonth]:
    """The same payments, cut by the quarter the money landed in."""

    facility = repositories.facilities.get(database, facility_id)
    found = collection_report(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    return collection_quarters(list(found.rows), zone=facility.timezone)
