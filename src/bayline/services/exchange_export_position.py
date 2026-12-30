"""The position exports: what the site holds, and what the whole business is owed.

`payment unapplied --by-carrier --export` and `report portfolio --export` write the two
position screens as CSV for the accountant, and both read the same service the screen does,
so a file cannot carry a figure the screen does not show.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.exchange import write_csv
from bayline.domain.finance import LateCharge, LateMonth
from bayline.domain.reports_money import (
    InvoiceMonth,
)
from bayline.services.payments_receipts import held_by_carrier, held_by_month
from bayline.services.portfolio import portfolio
from bayline.services.reports import drift_report
from bayline.store import repositories
from bayline.store.db import Database

PORTFOLIO_HEADERS = (
    "site_code",
    "site_name",
    "open_invoices",
    "outstanding_cents",
    "overdue_cents",
    "oldest_days_late",
    "disputes_open",
    "trailers_on_site",
)

HELD_BY_CARRIER_HEADERS = (
    "carrier_name",
    "receipt_count",
    "held_cents",
    "oldest_held_on",
    "oldest_days",
)


def export_portfolio(database: Database, *, as_of: datetime) -> str:
    """Every site's position as of a moment, one row each, as CSV.

    The rows come from ``services.portfolio.portfolio``, the reader the table and the page
    use, so the file the owner keeps cannot show a site total the screen does not.
    """

    return write_csv(
        PORTFOLIO_HEADERS,
        [
            {
                "site_code": row.facility.code,
                "site_name": row.facility.name,
                "open_invoices": row.open_invoices,
                "outstanding_cents": row.outstanding_cents,
                "overdue_cents": row.overdue_cents,
                "oldest_days_late": row.oldest_days_late,
                "disputes_open": row.disputes_open,
                "trailers_on_site": row.trailers_on_site,
            }
            for row in portfolio(database, as_of=as_of)
        ],
    )


def export_held_by_carrier(
    database: Database,
    *,
    facility_id: str | None = None,
    carrier_id: str | None = None,
    as_of: datetime | None = None,
) -> str:
    """What each carrier holds with the site, one row per carrier, as CSV.

    The rows come from ``services.payments.held_by_carrier``, the reader the screen and the
    page use, so the file the office sends to the accountant cannot carry a holding the page
    does not show.
    """

    rows = held_by_carrier(database, facility_id=facility_id, carrier_id=carrier_id, as_of=as_of)
    return write_csv(
        HELD_BY_CARRIER_HEADERS,
        [
            {
                "carrier_name": row.name,
                "receipt_count": row.receipt_count,
                "held_cents": row.held_cents,
                "oldest_held_on": row.oldest_held_on.isoformat(),
                "oldest_days": row.oldest_days,
            }
            for row in rows
        ],
    )


DRIFT_HEADERS = (
    "carrier_id",
    "carrier_name",
    "statement_cents",
    "invoices_cents",
    "difference_cents",
)


def export_drift(database: Database, *, carrier_id: str | None = None) -> str:
    """Each carrier's statement against its invoices, one row each, as CSV.

    The rows come from ``services.reports.drift_report``, the reader the table and the page
    use, so the file an accountant works in cannot show a difference the screen does not.
    """

    names = {carrier.id: carrier.name for carrier in repositories.carriers.list_all(database)}
    return write_csv(
        DRIFT_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "carrier_name": names.get(row.carrier_id, row.carrier_id),
                "statement_cents": row.statement_cents,
                "invoices_cents": row.invoices_cents,
                "difference_cents": row.difference_cents,
            }
            for row in drift_report(database, carrier_id=carrier_id)
        ],
    )


HELD_BY_MONTH_HEADERS = (
    "month_start",
    "receipt_count",
    "held_cents",
    "oldest_days",
)


def export_held_by_month(
    database: Database,
    *,
    facility_id: str | None = None,
    carrier_id: str | None = None,
    as_of: datetime | None = None,
) -> str:
    """The held money cut by the month it arrived, one row per month, as CSV.

    The rows come from ``services.payments.held_by_month``, the reader the table prints, so the
    file cannot hold a month the screen does not.
    """

    return write_csv(
        HELD_BY_MONTH_HEADERS,
        [
            {
                "month_start": month.month_start.isoformat(),
                "receipt_count": month.receipt_count,
                "held_cents": month.held_cents,
                "oldest_days": month.oldest_days,
            }
            for month in held_by_month(
                database, facility_id=facility_id, carrier_id=carrier_id, as_of=as_of
            )
        ],
    )


INVOICE_MONTH_HEADERS = (
    "month_start",
    "invoice_count",
    "billed_cents",
    "outstanding_cents",
    "settled_cents",
)


def export_invoice_months(months: list[InvoiceMonth]) -> str:
    """What a site billed month by month as CSV, with what is still owed and what settled."""

    return write_csv(
        INVOICE_MONTH_HEADERS,
        [
            {
                "month_start": month.month_start.isoformat(),
                "invoice_count": month.invoice_count,
                "billed_cents": month.billed_cents,
                "outstanding_cents": month.outstanding_cents,
                "settled_cents": month.settled_cents,
            }
            for month in months
        ],
    )


LATE_HEADERS = (
    "carrier_id",
    "late_invoices",
    "outstanding_cents",
    "days_late",
    "charge_cents",
)


def export_late(rows: list[LateCharge]) -> str:
    """What each carrier is late with as CSV, and what the charge for it would be.

    The outstanding figure is the one every screen reads; only the charge is the late report's
    own arithmetic, so the file and the page cannot disagree about what is owed.
    """

    return write_csv(
        LATE_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "late_invoices": len(row.invoices),
                "outstanding_cents": row.outstanding_cents,
                "days_late": row.days_late,
                "charge_cents": row.charge_cents,
            }
            for row in rows
        ],
    )


LATE_MONTH_HEADERS = (
    "month_start",
    "invoices",
    "outstanding_cents",
    "charge_cents",
)


def export_late_months(months: list[LateMonth]) -> str:
    """The late money by the month its bills fell due, as CSV."""

    return write_csv(
        LATE_MONTH_HEADERS,
        [
            {
                "month_start": month.month_start.isoformat(),
                "invoices": month.invoices,
                "outstanding_cents": month.outstanding_cents,
                "charge_cents": month.charge_cents,
            }
            for month in months
        ],
    )
