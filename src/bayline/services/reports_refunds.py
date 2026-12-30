"""What came in and what went back out, added up for a period.

The cash report and the refund reports read the same receipts table from two sides, and
both answer a period question rather than an invoice question. They live together so the
two sides of the money cannot drift apart.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.payments import unallocated_cents
from bayline.domain.refunds import Refund
from bayline.domain.reports_money import (
    CarrierReconciliation,
    CashRow,
    reconcile,
)
from bayline.domain.reports_money_cash import (
    MonthSlice,
    month_slices,
    quarter_slices,
)
from bayline.domain.reports_money_refunds import (
    RefundMonth,
    RefundSummary,
    RefundWeek,
    refund_months,
    refund_quarters,
    refund_summary,
    refund_weeks,
)
from bayline.store import repositories
from bayline.store.db import Database


def cash_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
    kind: str | None = None,
) -> list[CashRow]:
    """Every receipt that arrived in ``[start, end)``, with what it has settled.

    The applied figure is the receipt's allocations, which may have been made long
    after the money arrived, so this is cash movement rather than a balance. What
    is left unapplied is the same remainder `payment unapplied` reports.
    """

    rows: list[CashRow] = []
    for receipt in repositories.payments.list_for_facility(database, facility_id):
        if not start <= receipt.received_at < end:
            continue
        if carrier_id is not None and receipt.carrier_id != carrier_id:
            continue
        if kind is not None and kind != "receipt":
            continue
        applied = repositories.payment_allocations.allocated_total_cents(database, receipt.id)
        rows.append(
            CashRow(
                payment_id=receipt.id,
                kind="receipt",
                carrier_id=receipt.carrier_id,
                reference=receipt.reference or "",
                received_at=receipt.received_at,
                amount_cents=receipt.amount_cents,
                applied_cents=applied,
                unapplied_cents=unallocated_cents(
                    receipt,
                    allocated_cents=applied,
                    refunded_cents=repositories.refunds.refunded_from_receipt_cents(
                        database, receipt.id
                    ),
                ),
            )
        )
    for refund in repositories.refunds.list_for_facility(database, facility_id):
        if not start <= refund.refunded_at < end:
            continue
        if carrier_id is not None and refund.carrier_id != carrier_id:
            continue
        if kind is not None and kind != "refund":
            continue
        rows.append(
            CashRow(
                payment_id=refund.id,
                kind="refund",
                carrier_id=refund.carrier_id,
                reference=refund.reason,
                received_at=refund.refunded_at,
                amount_cents=refund.amount_cents,
                applied_cents=0,
                unapplied_cents=0,
            )
        )
    return sorted(rows, key=lambda row: (row.received_at, row.payment_id))


def cash_months(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
    kind: str | None = None,
) -> list[MonthSlice]:
    """A site's cash, month by month, from the same rows `report cash` prints.

    The period is read once and cut by month in the site's clock, so a month's figure is a
    sum over the rows behind it rather than a second query that could drift.
    """

    facility = repositories.facilities.get(database, facility_id)
    rows = cash_report(
        database, facility_id, start=start, end=end, carrier_id=carrier_id, kind=kind
    )
    return month_slices(rows=rows, zone=facility.timezone)


def cash_quarters(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
    kind: str | None = None,
) -> list[MonthSlice]:
    """A site's cash, quarter by quarter, from the same rows `report cash` prints."""

    facility = repositories.facilities.get(database, facility_id)
    rows = cash_report(
        database, facility_id, start=start, end=end, carrier_id=carrier_id, kind=kind
    )
    return quarter_slices(rows=rows, zone=facility.timezone)


def reconciliation_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CarrierReconciliation]:
    """One carrier's cash over a period, totalled from the rows `report cash` prints."""

    return reconcile(
        rows=cash_report(database, facility_id, start=start, end=end, carrier_id=carrier_id)
    )


def refund_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[RefundSummary]:
    """Money sent back at a facility in ``[start, end)``, per carrier.

    ``carrier_id`` narrows it to one account, which is what a call about a refund
    is about.
    """

    refunds = [
        refund
        for refund in repositories.refunds.list_for_facility(database, facility_id)
        if start <= refund.refunded_at < end
        and (carrier_id is None or refund.carrier_id == carrier_id)
    ]
    return refund_summary(refunds=refunds)


def refund_weeks_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[RefundWeek]:
    """Money sent back at a facility in ``[start, end)``, week by week.

    The refunds are the ones ``refund_report`` reads, so the weekly view and the per-carrier
    one are two readings of the same rows and cannot total differently.
    """

    facility = repositories.facilities.get(database, facility_id)
    refunds = [
        refund
        for refund in repositories.refunds.list_for_facility(database, facility_id)
        if start <= refund.refunded_at < end
        and (carrier_id is None or refund.carrier_id == carrier_id)
    ]
    return refund_weeks(refunds=refunds, zone=facility.timezone)


def refund_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[RefundMonth]:
    """Money sent back at a facility in ``[start, end)``, month by month.

    The refunds are the ones ``refund_weeks_report`` reads, so the month view and the week
    view are two readings of the same rows and cannot total differently.
    """

    facility = repositories.facilities.get(database, facility_id)
    refunds = [
        refund
        for refund in repositories.refunds.list_for_facility(database, facility_id)
        if start <= refund.refunded_at < end
        and (carrier_id is None or refund.carrier_id == carrier_id)
    ]
    return refund_months(refunds=refunds, zone=facility.timezone)


def refund_lines(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[Refund]:
    """Every refund in the period, oldest first, for the page a site keeps.

    `refund_report` answers "how much per carrier"; this answers "which ones", which
    is what the covering page prints under the totals.
    """

    refunds = [
        refund
        for refund in repositories.refunds.list_for_facility(database, facility_id)
        if start <= refund.refunded_at < end
        and (carrier_id is None or refund.carrier_id == carrier_id)
    ]
    return sorted(refunds, key=lambda refund: (refund.refunded_at, refund.id))


def refund_quarters_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[RefundMonth]:
    """Money sent back at a facility in ``[start, end)``, quarter by quarter."""

    facility = repositories.facilities.get(database, facility_id)
    refunds = [
        refund
        for refund in repositories.refunds.list_for_facility(database, facility_id)
        if start <= refund.refunded_at < end
        and (carrier_id is None or refund.carrier_id == carrier_id)
    ]
    return refund_quarters(refunds=refunds, zone=facility.timezone)
