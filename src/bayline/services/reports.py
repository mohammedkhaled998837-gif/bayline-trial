"""Report use cases: load the rows, then delegate the arithmetic to the domain."""

from __future__ import annotations

from datetime import datetime

from bayline.domain.finance import LateCharge, late_charges
from bayline.domain.invoicing import charged
from bayline.domain.reports_money import (
    CarrierReconciliation,
    DriftRow,
    HeldRow,
    WeekSlice,
    reconcile,
)
from bayline.domain.reports_money_cash import (
    week_slices,
)
from bayline.domain.reports_money_due import (
    DueMonth,
    DueRow,
    due_by_month,
    due_calendar,
)
from bayline.services.billing import outstanding_for
from bayline.services.drift import drift_rows
from bayline.services.payments_receipts import unapplied_receipts
from bayline.services.reports_refunds import cash_report
from bayline.store import repositories
from bayline.store.db import Database


def held_report(
    database: Database,
    *,
    as_of: datetime,
    carrier_id: str | None = None,
    facility_id: str | None = None,
) -> list[HeldRow]:
    """Every receipt still holding money, oldest first, with its age in days.

    The money itself is the same remainder `payment unapplied` reports; the age is
    measured from the day the cheque arrived, because that is the day the site started
    holding it.
    """

    return [
        HeldRow(
            receipt_id=receipt.id,
            carrier_id=receipt.carrier_id,
            facility_id=receipt.facility_id,
            reference=receipt.reference or "",
            received_at=receipt.received_at,
            held_cents=held_cents,
            age_days=max(0, (as_of - receipt.received_at).days),
        )
        for receipt, held_cents in unapplied_receipts(
            database, carrier_id=carrier_id, facility_id=facility_id
        )
    ]


def drift_report(database: Database, *, carrier_id: str | None = None) -> list[DriftRow]:
    """Every carrier's statement against the invoices that make it up.

    The comparison itself lives in `services.drift`, where the money check reads it too, so
    the report and the check cannot disagree about which carriers are out.
    """

    return drift_rows(database, carrier_id=carrier_id)


def facility_reconciliation(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    by_week: bool = False,
    carrier_id: str | None = None,
) -> list[CarrierReconciliation] | list[WeekSlice]:
    """One site's cash over a period, by carrier or week by week.

    The rows come from `cash_report`, so the site's totals, the week's totals and the
    rows behind them are one set of facts; only the grouping changes.
    """

    rows = cash_report(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    if by_week:
        facility = repositories.facilities.get(database, facility_id)
        return week_slices(rows=rows, zone=facility.timezone)
    return reconcile(rows=rows)


def late_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    grace_days: int = 0,
    annual_basis_points: int = 0,
    carrier_id: str | None = None,
) -> list[LateCharge]:
    """What is late at a facility, and what the charge for it would be.

    The outstanding figure is the one every screen reads, so the late report cannot
    disagree with the invoice page about how much is owed; only the charge is this
    report's own arithmetic.
    """

    invoices = [
        invoice
        for invoice in repositories.invoices.list_for_facility(
            database, facility_id, carrier_id=carrier_id
        )
        if charged(invoice)
    ]
    return late_charges(
        invoices=invoices,
        outstanding={invoice.id: outstanding_for(database, invoice) for invoice in invoices},
        as_of=as_of,
        grace_days=grace_days,
        annual_basis_points=annual_basis_points,
    )


def due_by_month_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    within_days: int = 14,
    carrier_id: str | None = None,
) -> list[DueMonth]:
    """What falls due at a facility, month by month, from the rows the calendar prints.

    A window of ninety days is a quarter of expected money, and the office reads it by the
    month it lands in. The rows come from ``due_report``, so the forecast and the calling
    sheet cannot count different invoices.
    """

    facility = repositories.facilities.get(database, facility_id)
    rows = due_report(
        database,
        facility_id,
        as_of=as_of,
        within_days=within_days,
        carrier_id=carrier_id,
    )
    return due_by_month(rows=rows, zone=facility.timezone)


def due_report(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    within_days: int = 14,
    carrier_id: str | None = None,
) -> list[DueRow]:
    """What falls due at a facility inside the next ``within_days`` days.

    The figure on each row is what the invoice still owes at ``as_of``, so a carrier
    that has paid half shows half, and one whose invoice is covered by a credit note
    is not on the list at all. ``within_days`` of zero is today alone.
    """

    invoices = [
        invoice
        for invoice in repositories.invoices.list_for_facility(
            database, facility_id, carrier_id=carrier_id
        )
        if charged(invoice)
    ]
    return due_calendar(
        invoices=invoices,
        as_of=as_of,
        within_days=within_days,
        outstanding={
            invoice.id: outstanding_for(database, invoice, as_of=as_of) for invoice in invoices
        },
    )
