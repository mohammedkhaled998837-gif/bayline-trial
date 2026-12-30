"""The detention reports: what was billed for the trailers that stayed too long.

Detention is the product's money, and its reports read the invoices and the departures once, then
group them by the week, the month or the quarter the trailer left. They live together because
every cut is the same loop with a different bucket, which is what keeps a quarter the sum of its
months.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.detention_carriers import DetentionCarrierMonth, detention_carrier_months
from bayline.domain.detention_reports import (
    DetentionMonth,
    DetentionQuarter,
    DetentionSummary,
    DetentionWeek,
    detention_months,
    detention_quarters,
    detention_summary,
    detention_weeks,
)
from bayline.domain.invoicing import Invoice
from bayline.services.gate import visits_in_window
from bayline.store import repositories
from bayline.store.db import Database


def detention_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[DetentionSummary]:
    """Detention billed at a facility for invoices whose period touches the window.

    ``carrier_id`` narrows it to one account's invoices, which is what a carrier
    disputing its bill is asking about.
    """

    invoices = [
        invoice
        for invoice in repositories.invoices.list_for_facility(database, facility_id)
        if invoice.period_start < end
        and invoice.period_end > start
        and (carrier_id is None or invoice.carrier_id == carrier_id)
    ]
    return detention_summary(invoices=invoices)


def _detention_inputs(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None,
) -> tuple[list[Invoice], dict[str, datetime], str]:
    """The invoices, the departures and the clock the detention cuts are read from.

    The week cut and the month cut read the same three things, so they are gathered
    once here: a second reader could see a different set of visits and disagree with
    the first about how much detention the site billed.
    """

    facility = repositories.facilities.get(database, facility_id)
    invoices = [
        invoice
        for invoice in repositories.invoices.list_for_facility(database, facility_id)
        if invoice.period_start < end
        and invoice.period_end > start
        and (carrier_id is None or invoice.carrier_id == carrier_id)
    ]
    departures = {
        visit.appointment_id: visit.departure_at
        for visit in visits_in_window(database, facility_id, start=start, end=end)
        if visit.appointment_id is not None and visit.departure_at is not None
    }
    return invoices, departures, facility.timezone


def detention_weeks_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[DetentionWeek]:
    """Detention billed at a facility, week by week, for invoices touching the window.

    Each line is placed in the week its trailer left: the gate visits in the window are
    read once and turned into a map from appointment to departure, so the whole report
    costs one visit query rather than one per line.
    """

    invoices, departures, zone = _detention_inputs(
        database, facility_id, start=start, end=end, carrier_id=carrier_id
    )
    return detention_weeks(invoices=invoices, departures=departures, zone=zone)


def detention_carrier_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[DetentionCarrierMonth]:
    """Detention billed at a facility per carrier per month, from the rows the other cuts read."""

    invoices, departures, zone = _detention_inputs(
        database, facility_id, start=start, end=end, carrier_id=carrier_id
    )
    return detention_carrier_months(invoices=invoices, departures=departures, zone=zone)


def detention_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[DetentionMonth]:
    """Detention billed at a facility, month by month, from the rows the week cut reads."""

    invoices, departures, zone = _detention_inputs(
        database, facility_id, start=start, end=end, carrier_id=carrier_id
    )
    return detention_months(invoices=invoices, departures=departures, zone=zone)


def detention_quarters_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[DetentionQuarter]:
    """Detention billed at a facility, quarter by quarter, from the rows the month cut reads."""

    invoices, departures, zone = _detention_inputs(
        database, facility_id, start=start, end=end, carrier_id=carrier_id
    )
    return detention_quarters(invoices=invoices, departures=departures, zone=zone)
