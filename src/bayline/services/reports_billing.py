"""The billing-period reports: what was raised, what was covered and what was missed.

Draft invoices nobody issued, stays nobody billed, the tax behind the bill and the credit
notes given back. Each one reads the invoices the site already stores and counts them.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.credits import raised_within
from bayline.domain.invoicing import stands
from bayline.domain.reports_billing import (
    CreditRow,
    LineKindTotal,
    StaleDraft,
    TaxMonth,
    TaxSlice,
    UnbilledVisit,
    credit_rows,
    line_mix,
    stale_drafts,
    tax_billed,
    tax_by_month,
    unbilled_visits,
)
from bayline.services.gate import visits_in_window
from bayline.store import repositories
from bayline.store.db import Database


def unbilled_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[UnbilledVisit]:
    """Finished stays at a site that no invoice line covers.

    A void invoice covers nothing: it was taken back, so the visit it named is unbilled
    again and belongs on the list. A draft still counts as covering the visit, because the
    bill exists and the stale-draft report is where an abandoned one is chased.
    """

    codes = {carrier.id: carrier.code for carrier in repositories.carriers.list_all(database)}
    billed = {
        line.appointment_id
        for invoice in repositories.invoices.list_for_facility(database, facility_id)
        if stands(invoice)
        for line in invoice.lines
        if line.appointment_id is not None
    }
    return unbilled_visits(
        visits=visits_in_window(database, facility_id, start=start, end=end),
        billed_appointments=billed,
        codes=codes,
        start=start,
        end=end,
    )


def line_mix_report(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> list[LineKindTotal]:
    """What each kind of invoice line billed at a site inside a window."""

    return line_mix(
        invoices=repositories.invoices.list_for_facility(database, facility_id),
        start=start,
        end=end,
    )


def tax_report(database: Database, facility_id: str, *, start: datetime, end: datetime) -> TaxSlice:
    """Sales tax billed at a site inside a window, less the tax its credits gave back."""

    return tax_billed(
        invoices=repositories.invoices.list_for_facility(database, facility_id),
        notes=repositories.credit_notes.list_for_facility(database, facility_id),
        raised_in_window=lambda note: raised_within(note, after=start, before=end),
        start=start,
        end=end,
    )


def credits_report(
    database: Database,
    facility_id: str,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CreditRow]:
    """Credit notes raised at a site inside a window, earliest first."""

    codes = {carrier.id: carrier.code for carrier in repositories.carriers.list_all(database)}
    notes = [
        note
        for note in repositories.credit_notes.list_for_facility(database, facility_id)
        if carrier_id is None or note.carrier_id == carrier_id
    ]
    invoices = {
        invoice.id: invoice.number
        for invoice in repositories.invoices.list_for_facility(database, facility_id)
    }
    return credit_rows(
        notes=notes,
        codes=codes,
        invoice_numbers=invoices,
        start=start,
        end=end,
    )


def stale_drafts_report(
    database: Database, facility_id: str, *, as_of: datetime, days: int = 7
) -> list[StaleDraft]:
    """Draft invoices at a site that have sat unissued past the given days."""

    codes = {carrier.id: carrier.code for carrier in repositories.carriers.list_all(database)}
    return stale_drafts(
        invoices=repositories.invoices.list_for_facility(database, facility_id),
        codes=codes,
        as_of=as_of,
        days=days,
    )


def tax_months_report(database: Database, facility_id: str, *, zone: str) -> list[TaxMonth]:
    """Sales tax month by month, netted against the credits raised in each month.

    The invoices and the notes are the ones ``tax_report`` reads, cut by month in the site's
    clock, so a month's figure and the window it sits in cannot disagree.
    """

    return tax_by_month(
        invoices=repositories.invoices.list_for_facility(database, facility_id),
        notes=repositories.credit_notes.list_for_facility(database, facility_id),
        zone=zone,
    )


def tax_by_site(
    database: Database, *, start: datetime, end: datetime
) -> list[tuple[str, TaxSlice]]:
    """The tax figure for every site, in the order the sites are kept.

    A group files one return over its sites, and the figure has to be the sum of what each
    site's own report says - the same reader, run once per site - rather than a second
    calculation over the whole database that could drift from the per-site one.
    """

    return [
        (facility.code, tax_report(database, facility.id, start=start, end=end))
        for facility in repositories.facilities.list_all(database)
    ]


def tax_months_by_site(database: Database) -> list[tuple[str, list[TaxMonth]]]:
    """Each site's tax month by month, in the order the sites are kept.

    A group files one return a month, so the months have to be read in each site's own clock
    and added up by the caller: a site in Cairo and a site in Cairo's own timezone are two
    different months of the same instant.
    """

    return [
        (facility.code, tax_months_report(database, facility.id, zone=facility.timezone))
        for facility in repositories.facilities.list_all(database)
    ]
