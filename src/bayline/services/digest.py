"""Gather the week's numbers for the digest page.

Each fact already has an owner elsewhere: the portfolio knows the per-site
position, the reminders know who is late, and the repositories know what was
issued, credited and received. This service only asks them and adds nothing of
its own, so the page can never disagree with the command it summarises.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from bayline.domain.days import day_of
from bayline.domain.digest import CarrierOverdue, CarrierOverLimit, Digest, WeekMovement
from bayline.domain.disputes import Dispute
from bayline.domain.invoicing import (
    charged,
)
from bayline.domain.portfolio import FacilityPosition
from bayline.services.portfolio import portfolio
from bayline.services.reminders import overdue_reminders
from bayline.services.reports_credit import credit_report
from bayline.services.statements import held
from bayline.services.worklist import worklist_by_site
from bayline.store import repositories
from bayline.store.db import Database

TOP_CARRIERS = 5


def late_carriers(
    database: Database, sites: tuple[FacilityPosition, ...], *, as_of: datetime
) -> tuple[CarrierOverdue, ...]:
    """The carriers who are late, worst first, one row per carrier across sites.

    A carrier working two sites is one row on the page, not two: the invoices and
    the money add up, and the age is the oldest of them.

    The digest asks for every overdue bill, promised or not: the letter may hold one back
    because the site agreed to wait, but the week's overdue figure is the same money the
    aging report shows, and two surfaces of the product cannot disagree about what is late.
    What the carriers promised for the days ahead is reported beside it instead.
    """

    late: dict[str, CarrierOverdue] = {}
    for site in sites:
        for reminder in overdue_reminders(
            database,
            site.facility.id,
            as_of=as_of,
            honour_promises=False,
        ):
            previous = late.get(reminder.carrier.code)
            late[reminder.carrier.code] = CarrierOverdue(
                code=reminder.carrier.code,
                name=reminder.carrier.name,
                invoices=(previous.invoices if previous else 0) + len(reminder.lines),
                overdue_cents=(previous.overdue_cents if previous else 0) + reminder.total_cents,
                oldest_days_late=max(
                    previous.oldest_days_late if previous else 0, reminder.oldest_days_late
                ),
            )
    return tuple(
        sorted(late.values(), key=lambda row: (-row.overdue_cents, row.code))[:TOP_CARRIERS]
    )


def week_movement(
    database: Database, sites: tuple[FacilityPosition, ...], *, start: datetime, as_of: datetime
) -> WeekMovement:
    """What was billed, credited and collected inside the week."""

    issued = 0
    billed = 0
    credited = 0
    collected = 0
    refunded = 0
    written_off = 0
    for site in sites:
        facility_id = site.facility.id
        invoices = repositories.invoices.list_for_facility(database, facility_id)
        standing = {invoice.id for invoice in invoices if charged(invoice)}
        for invoice in invoices:
            if not charged(invoice) or invoice.issued_at is None:
                continue
            if start <= invoice.issued_at <= as_of:
                issued += 1
                billed += invoice.total_cents
        # A credit note on an invoice that was then voided came back with it, so the
        # week it was raised in does not get to count it.
        credited += sum(
            note.amount_cents
            for note in repositories.credit_notes.list_for_facility(database, facility_id)
            if start <= note.created_at <= as_of and note.invoice_id in standing
        )
        collected += sum(
            receipt.amount_cents
            for receipt in repositories.payments.list_for_facility(database, facility_id)
            if start <= receipt.received_at <= as_of
        )
        refunded += sum(
            refund.amount_cents
            for refund in repositories.refunds.list_for_facility(database, facility_id)
            if start <= refund.refunded_at <= as_of
        )
        written_off += _written_off(database, facility_id, start=start, as_of=as_of)
    return WeekMovement(
        invoices_issued=issued,
        billed_cents=billed,
        credited_cents=credited,
        collected_cents=collected,
        refunded_cents=refunded,
        written_off_cents=written_off,
    )


def open_disputes(database: Database, sites: tuple[FacilityPosition, ...]) -> list[Dispute]:
    """Every dispute still open at any of the sites the digest covers."""

    wanted = {site.facility.id for site in sites}
    return [
        dispute
        for dispute in repositories.disputes.list_open(database)
        if repositories.invoices.get(database, dispute.invoice_id).facility_id in wanted
    ]


def over_limit_accounts(database: Database) -> tuple[CarrierOverLimit, ...]:
    """The accounts already past their ceiling, the furthest past first.

    The credit report answers the same question for one reader who went looking for it. The
    digest names the accounts so the week starts with them, and it reads the report's rows
    rather than working the ceiling out again.
    """

    rows = [row for row in credit_report(database) if row.over]
    return tuple(
        CarrierOverLimit(
            code=row.code,
            name=repositories.carriers.get(database, row.carrier_id).name,
            limit_cents=row.limit_cents,
            owed_cents=row.outstanding_cents,
        )
        for row in sorted(rows, key=lambda row: row.room_cents or 0)
    )


def weekly_digest(database: Database, *, as_of: datetime, days: int = 7) -> Digest:
    """Everything the weekly page shows, as of the end of the week."""

    start = as_of - timedelta(days=days)
    sites = tuple(portfolio(database, as_of=as_of))
    disputes = open_disputes(database, sites)
    return Digest(
        sites=sites,
        late_carriers=late_carriers(database, sites, as_of=as_of),
        movement=week_movement(database, sites, start=start, as_of=as_of),
        held_cents=held(database, [site.facility for site in sites]),
        promised_cents=promised_ahead(database, sites, as_of=as_of),
        calls_today=len(worklist_by_site(database, as_of=as_of)),
        over_limit=over_limit_accounts(database),
        disputes_open=len(disputes),
        oldest_dispute_days=max((as_of - dispute.opened_at).days for dispute in disputes)
        if disputes
        else 0,
    )


def _written_off(database: Database, facility_id: str, *, start: datetime, as_of: datetime) -> int:
    """What the site gave up on inside the week."""

    return sum(
        row.amount_cents
        for row in repositories.write_offs.list_for_facility(database, facility_id)
        if start <= row.written_at <= as_of and row.reversed_at is None
    )


def promised_ahead(
    database: Database, sites: tuple[FacilityPosition, ...], *, as_of: datetime, days: int = 7
) -> int:
    """What carriers promised to pay in the week after ``as_of``.

    The money is not late and not paid: it is the week's expected arrival, and the digest
    names it so the overdue figure does not read as if nobody had called.
    """

    total = 0
    for site in sites:
        zone = site.facility.timezone
        today = day_of(as_of, zone)
        horizon = today + timedelta(days=days)
        total += sum(
            row.amount_cents
            for row in repositories.promises.list_for_facility(database, site.facility.id)
            if row.state == "open" and today <= row.promised_for <= horizon
        )
    return total
