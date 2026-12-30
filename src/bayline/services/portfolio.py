"""One row per site: what is open, what is late, what is still on the yard."""

from __future__ import annotations

from datetime import datetime

from bayline.domain.invoicing_terms import issued_by
from bayline.domain.portfolio import FacilityPosition
from bayline.services.billing import outstanding_cents
from bayline.services.reports_exposure import exposure_report
from bayline.store import repositories
from bayline.store.db import Database


def facility_position(database: Database, facility_id: str, *, as_of: datetime) -> FacilityPosition:
    """Everything the portfolio shows for one site."""

    facility = repositories.facilities.get(database, facility_id)
    invoices = [
        invoice
        for invoice in repositories.invoices.list_for_facility(
            database, facility_id, status="issued"
        )
        if issued_by(invoice, as_of) is not None
    ]
    outstanding = 0
    overdue = 0
    oldest = 0
    for invoice in invoices:
        owing = outstanding_cents(database, invoice.id, as_of=as_of)
        outstanding += owing
        if invoice.due_at is None or invoice.due_at >= as_of or not owing:
            continue
        overdue += owing
        oldest = max(oldest, (as_of - invoice.due_at).days)
    disputes = [
        dispute
        for dispute in repositories.disputes.list_open(database)
        if repositories.invoices.get(database, dispute.invoice_id).facility_id == facility_id
    ]
    return FacilityPosition(
        facility=facility,
        open_invoices=len(invoices),
        outstanding_cents=outstanding,
        overdue_cents=overdue,
        oldest_days_late=oldest,
        disputes_open=len(disputes),
        trailers_on_site=len(exposure_report(database, facility_id, as_of=as_of)),
    )


def portfolio(database: Database, *, as_of: datetime) -> list[FacilityPosition]:
    """Every site, ordered by code so two runs line up row for row."""

    facilities = sorted(repositories.facilities.list_all(database), key=lambda site: site.code)
    return [facility_position(database, facility.id, as_of=as_of) for facility in facilities]
