"""The per-carrier reports: what a carrier owes by age, and how it books and turns up.

Both read rows the site already stores: the open invoices and their outstanding figures for
aging, and the bookings and gate events for the scorecard.
"""

from __future__ import annotations

from datetime import date, datetime

from bayline.domain.carrier_scorecards import CarrierScorecard, carrier_scorecards, scorecard_months
from bayline.domain.invoicing import Invoice
from bayline.domain.reports_money_aging import (
    AgingBucket,
    CarrierAging,
    aging_by_carrier,
    invoice_aging,
)
from bayline.services.billing import outstanding_for
from bayline.services.gate import visits_in_window
from bayline.store import repositories
from bayline.store.db import Database


def _aging_inputs(
    database: Database, facility_id: str, *, as_of: datetime, carrier_id: str | None
) -> tuple[list[Invoice], dict[str, int]]:
    """The invoices and what each still owes, read once for both ageing views.

    The site view and the per-carrier view are two readings of one calculation, so they read
    one set of rows here rather than each building its own: two lists built twice is how a
    total and the rows under it start to disagree.
    """

    invoices = repositories.invoices.list_for_facility(database, facility_id, carrier_id=carrier_id)
    return invoices, {
        invoice.id: outstanding_for(database, invoice, as_of=as_of) for invoice in invoices
    }


def aging_report(
    database: Database, facility_id: str, *, as_of: datetime, carrier_id: str | None = None
) -> list[AgingBucket]:
    """Outstanding invoices at a facility grouped by age, net of credit notes.

    ``carrier_id`` narrows the report to one account, which is what a chase call
    is about; the buckets are the same buckets either way.
    """

    invoices, outstanding = _aging_inputs(database, facility_id, as_of=as_of, carrier_id=carrier_id)
    return invoice_aging(
        invoices=invoices,
        as_of=as_of,
        outstanding=outstanding,
        promised=_promised_inputs(database, invoices),
    )


def aging_by_carrier_report(
    database: Database, facility_id: str, *, as_of: datetime, carrier_id: str | None = None
) -> list[CarrierAging]:
    """Outstanding invoices at a facility, aged per carrier.

    The invoices and the outstanding figures are the ones ``aging_report`` reads, so the
    per-carrier view and the site view are two readings of one calculation.
    """

    invoices, outstanding = _aging_inputs(database, facility_id, as_of=as_of, carrier_id=carrier_id)
    return aging_by_carrier(
        invoices=invoices,
        as_of=as_of,
        outstanding=outstanding,
        promised=_promised_inputs(database, invoices),
    )


def scorecard_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    grace_minutes: int = 0,
    carrier_id: str | None = None,
) -> list[CarrierScorecard]:
    """Booking outcomes and arrival punctuality per carrier for a window.

    ``carrier_id`` narrows the scorecard to one account, which is what a
    conversation about that carrier's punctuality is about.
    """

    appointments = [
        appointment
        for appointment in repositories.appointments.list_for_facility(
            database, facility_id, start, end
        )
        if carrier_id is None or appointment.carrier_id == carrier_id
    ]
    visits = [
        visit
        for visit in visits_in_window(database, facility_id, start=start, end=end)
        if carrier_id is None or visit.carrier_id == carrier_id
    ]
    return carrier_scorecards(
        appointments=appointments,
        visits=visits,
        grace_minutes=grace_minutes,
    )


def scorecard_months_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    grace_minutes: int = 0,
    carrier_id: str | None = None,
) -> list[tuple[date, CarrierScorecard]]:
    """Booking outcomes per carrier per month, from the rows the single window scores."""

    facility = repositories.facilities.get(database, facility_id)
    appointments = [
        appointment
        for appointment in repositories.appointments.list_for_facility(
            database, facility_id, start, end
        )
        if carrier_id is None or appointment.carrier_id == carrier_id
    ]
    visits = [
        visit
        for visit in visits_in_window(database, facility_id, start=start, end=end)
        if carrier_id is None or visit.carrier_id == carrier_id
    ]
    return scorecard_months(
        appointments=appointments,
        visits=visits,
        grace_minutes=grace_minutes,
        zone=facility.timezone,
    )


def _promised_inputs(database: Database, invoices: list[Invoice]) -> dict[str, int]:
    """What each invoice's carrier promised to pay on a day that has not passed.

    The promised day is the site's own calendar day, so the map is built from the promise
    rows alone: a promise whose day went by is not being waited on, and a bill with two open
    promises cannot exist because the command refuses the second.
    """

    promised: dict[str, int] = {}
    for invoice in invoices:
        total = sum(
            row.amount_cents
            for row in repositories.promises.list_for_invoice(database, invoice.id)
            if row.state == "open"
        )
        if total:
            promised[invoice.id] = total
    return promised
