"""What was billed, cut by month, by quarter and per carrier.

The three cuts read the same invoice rows at three distances, so they sit together here and
the commands that draft, issue and void an invoice stay in `invoicing.py`.
"""

from __future__ import annotations

from datetime import date, datetime

from bayline.domain.invoicing import (
    Invoice,
)
from bayline.domain.reports_money import (
    InvoiceCarrier,
    InvoiceMonth,
)
from bayline.domain.reports_money_aging import (
    months_back,
)
from bayline.domain.reports_money_dates import (
    quarter_start_of,
)
from bayline.services.billing import outstanding_for
from bayline.store import repositories
from bayline.store.db import Database


def invoice_months_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    months: int = 6,
    carrier_id: str | None = None,
    status: str | None = None,
) -> list[InvoiceMonth]:
    """Billing at a facility month by month, oldest month first.

    The invoices are the facility's own, grouped by the month they were raised in the site's
    clock, and each month's outstanding figure is the one ``outstanding_for`` answers for the
    invoices in it - the same reader the invoice list and the aging report use, so a month's
    total and the list it came from cannot disagree.
    """

    zone = as_of.tzinfo
    invoices = repositories.invoices.list_for_facility(database, facility_id, carrier_id=carrier_id)
    buckets: dict[date, list[Invoice]] = {}
    for invoice in invoices:
        if status is not None and invoice.status != status:
            continue
        if invoice.issued_at is None or invoice.status == "void":
            # A draft was never billed and a void bill was taken back, so neither belongs in
            # what the month was billed: counting a void one would show the month as billed
            # and settled at once, which is money the site never charged.
            continue
        raised = invoice.issued_at.astimezone(zone) if zone is not None else invoice.issued_at
        key = raised.date().replace(day=1)
        buckets.setdefault(key, []).append(invoice)
    rows: list[InvoiceMonth] = []
    for step in range(months - 1, -1, -1):
        year, month = months_back(as_of.date().replace(day=1), step)
        key = date(year, month, 1)
        held = buckets.get(key, [])
        rows.append(
            InvoiceMonth(
                month_start=key,
                invoice_count=len(held),
                billed_cents=sum(invoice.total_cents for invoice in held),
                outstanding_cents=sum(
                    outstanding_for(database, invoice, as_of=as_of) for invoice in held
                ),
            )
        )
    return rows


def invoice_quarters_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    quarters: int = 4,
    carrier_id: str | None = None,
    status: str | None = None,
) -> list[InvoiceMonth]:
    """Billing at a facility quarter by quarter, oldest quarter first.

    The same invoices the month trend reads, bucketed by the calendar quarter they were
    raised in and closed at the quarter's own day, so a quarter is exactly the three months
    inside it. ``month_start`` carries the quarter's first day, the field the month cut
    fills, so a caller names a period one way whichever cut it asked for.
    """

    zone = as_of.tzinfo
    invoices = repositories.invoices.list_for_facility(database, facility_id, carrier_id=carrier_id)
    buckets: dict[date, list[Invoice]] = {}
    for invoice in invoices:
        if status is not None and invoice.status != status:
            continue
        if invoice.issued_at is None or invoice.status == "void":
            # A draft was never billed and a void bill was taken back: neither belongs in
            # what a quarter was billed, on the same rule the month trend follows.
            continue
        raised = invoice.issued_at.astimezone(zone) if zone is not None else invoice.issued_at
        buckets.setdefault(quarter_start_of(raised, str(zone)), []).append(invoice)
    rows: list[InvoiceMonth] = []
    this_quarter = quarter_start_of(as_of, str(zone))
    for step in range(quarters - 1, -1, -1):
        year, month = months_back(this_quarter, 3 * step)
        key = date(year, month, 1)
        held = buckets.get(key, [])
        rows.append(
            InvoiceMonth(
                month_start=key,
                invoice_count=len(held),
                billed_cents=sum(invoice.total_cents for invoice in held),
                outstanding_cents=sum(
                    outstanding_for(database, invoice, as_of=as_of) for invoice in held
                ),
            )
        )
    return rows


def invoice_carriers_report(
    database: Database, facility_id: str, *, as_of: datetime, carrier_id: str | None = None
) -> list[InvoiceCarrier]:
    """What each carrier was billed at a site, the account that owes the most first.

    The invoices are the site's own, filtered the way the plain list filters them, and a void
    bill is left out because it was never billed. The order is by what is still owed, because
    the roll-up is read to decide who to chase.
    """

    invoices = repositories.invoices.list_for_facility(database, facility_id, carrier_id=carrier_id)
    totals: dict[str, list[int]] = {}
    for invoice in invoices:
        if invoice.status == "void":
            continue
        entry = totals.setdefault(invoice.carrier_id, [0, 0, 0])
        entry[0] += 1
        entry[1] += invoice.total_cents
        entry[2] += outstanding_for(database, invoice, as_of=as_of)
    rows = [
        InvoiceCarrier(
            carrier_id=key,
            name=repositories.carriers.get(database, key).name,
            invoice_count=values[0],
            billed_cents=values[1],
            outstanding_cents=values[2],
        )
        for key, values in totals.items()
    ]
    return sorted(rows, key=lambda row: (-row.outstanding_cents, row.name))
