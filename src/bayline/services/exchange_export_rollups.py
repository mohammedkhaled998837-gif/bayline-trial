"""The roll-up files: credits, ageing and open disputes, one line per period or account.

These are the CSV files the portfolio and the held-money files do not carry. They read the
same roll-up rows the pages print, so a site that exports the ageing per carrier and one that
reads it on screen are looking at one calculation.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.disputes import CarrierDisputes
from bayline.domain.exchange import write_csv
from bayline.domain.reports_money_aging import AgingMonth
from bayline.services.credits_reports import (
    credits_by_carrier,
    credits_by_month,
)
from bayline.services.reports_carriers import aging_by_carrier_report
from bayline.store import repositories
from bayline.store.db import Database

CREDIT_MONTH_HEADERS = (
    "month_start",
    "notes",
    "credited_cents",
    "tax_cents",
    "net_cents",
    "reversed_notes",
    "reversed_cents",
)


CREDIT_CARRIER_HEADERS = (
    "carrier_name",
    "notes",
    "credited_cents",
    "tax_cents",
    "net_cents",
    "reversed_notes",
    "reversed_cents",
)


def export_credits_by_month(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    raised_after: datetime | None = None,
    raised_before: datetime | None = None,
) -> str:
    """The credit notes added up by month, as CSV.

    The rows come from ``services.credits.credits_by_month``, the reader the table prints, so
    the file a bookkeeper closes the month in cannot hold a credit the screen does not.
    """

    return write_csv(
        CREDIT_MONTH_HEADERS,
        [
            {
                "month_start": month.month_start.isoformat(),
                "notes": month.notes,
                "credited_cents": month.credited_cents,
                "tax_cents": month.tax_cents,
                "net_cents": month.net_cents,
                "reversed_notes": month.reversed_notes,
                "reversed_cents": month.reversed_cents,
            }
            for month in credits_by_month(
                database,
                facility_id,
                carrier_id=carrier_id,
                raised_after=raised_after,
                raised_before=raised_before,
            )
        ],
    )


def export_credits_by_carrier(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    raised_after: datetime | None = None,
    raised_before: datetime | None = None,
) -> str:
    """The credit notes added up per carrier, as CSV, from the reader the table prints."""

    return write_csv(
        CREDIT_CARRIER_HEADERS,
        [
            {
                "carrier_name": carrier.name,
                "notes": carrier.notes,
                "credited_cents": carrier.credited_cents,
                "tax_cents": carrier.tax_cents,
                "net_cents": carrier.net_cents,
                "reversed_notes": carrier.reversed_notes,
                "reversed_cents": carrier.reversed_cents,
            }
            for carrier in credits_by_carrier(
                database,
                facility_id,
                carrier_id=carrier_id,
                raised_after=raised_after,
                raised_before=raised_before,
            )
        ],
    )


def export_aging_by_carrier(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    carrier_id: str | None = None,
) -> str:
    """Each carrier's outstanding invoices per age band, as CSV, one row per carrier.

    The bands are the site's own, read from the rows the table prints, so the file cannot
    put money in a band the screen does not. A carrier with nothing owed is not a row.
    """

    rolled = aging_by_carrier_report(database, facility_id, as_of=as_of, carrier_id=carrier_id)
    labels = [bucket.label for bucket in rolled[0].buckets] if rolled else []
    headers = ("carrier_name", *labels, "total_cents")
    names = {carrier.id: carrier.name for carrier in repositories.carriers.list_all(database)}
    return write_csv(
        headers,
        [
            {
                "carrier_name": names.get(carrier.carrier_id, carrier.carrier_id),
                **{bucket.label: bucket.total_cents for bucket in carrier.buckets},
                "total_cents": carrier.total_cents,
            }
            for carrier in rolled
        ],
    )


AGING_MONTH_HEADERS = (
    "month_end",
    "band_0_30_cents",
    "band_31_60_cents",
    "band_61_90_cents",
    "band_90_plus_cents",
    "total_cents",
)


def export_aging_months(months: list[AgingMonth]) -> str:
    """The age bands at each month end as CSV, one row per close.

    The four bands keep their own columns rather than a total, because the point of the file
    is the movement between them, and a total alone would hide a site whose money is drifting
    into the oldest band while the sum stays flat.
    """

    return write_csv(
        AGING_MONTH_HEADERS,
        [
            {
                "month_end": month.month_end.isoformat(),
                "band_0_30_cents": month.bands[0],
                "band_31_60_cents": month.bands[1],
                "band_61_90_cents": month.bands[2],
                "band_90_plus_cents": month.bands[3],
                "total_cents": month.total_cents,
            }
            for month in months
        ],
    )


def export_disputes_by_carrier(carriers: list[CarrierDisputes]) -> str:
    """The open objections per carrier as CSV, the same rows the page prints."""

    return write_csv(
        DISPUTE_CARRIER_HEADERS,
        [
            {
                "carrier_id": row.carrier_id,
                "carrier_name": row.name,
                "open_count": row.open_count,
                "contested_cents": row.contested_cents,
                "oldest_days": row.oldest_days,
            }
            for row in carriers
        ],
    )


DISPUTE_CARRIER_HEADERS = (
    "carrier_id",
    "carrier_name",
    "open_count",
    "contested_cents",
    "oldest_days",
)
