"""What the site has to do today, gathered from the reads that already answer it.

No money is worked out here. The overdue invoices come from the balance the invoice page
shows, the promises whose day passed come from the promise report, and the disputes come from
the dispute repository - three readings of rows that already exist, put in one order.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

from bayline.domain.days import day_of
from bayline.domain.worklist import (
    CHASE,
    DISPUTE,
    OVER_LIMIT,
    PROMISE_PAST_ITS_DAY,
    WorkItem,
    worklist,
)
from bayline.money import format_usd
from bayline.services.billing import outstanding_for
from bayline.services.reports_credit import over_the_limit
from bayline.services.reports_promises import past_their_day
from bayline.store import repositories
from bayline.store.db import Database


def _over_limit_note(limit_cents: int, owed_cents: int) -> str:
    """The call's note in money, saying how far past the ceiling the account already is.

    The note is read on a phone by somebody about to make the call, so it says the figure the
    carrier will recognise: the ceiling and the amount it is over by, not a count of cents.
    """

    return f"{format_usd(owed_cents - limit_cents)} past its {format_usd(limit_cents)} limit"


def worklist_for(database: Database, facility_id: str, *, as_of: datetime) -> list[WorkItem]:
    """Everything the site has to call about, in the order the calls are made.

    A bill a carrier promised to pay is not a chase call, so it is left out of the late list
    while the promise holds; the promise's own day puts it back here when the day passes.
    """

    facility = repositories.facilities.get(database, facility_id)
    today = day_of(as_of, facility.timezone)
    waiting = _waiting_on_a_promise(database, facility_id, today=today)
    items = _promise_items(database, facility_id, today=today)
    items.extend(_dispute_items(database, facility_id, as_of=as_of))
    limit_items, limit_ids = _limit_items(database, facility_id, as_of=as_of, skip=waiting)
    items.extend(limit_items)
    items.extend(_chase_items(database, facility_id, as_of=as_of, skip=waiting | limit_ids))
    return worklist([_on(item, facility.code) for item in items])


def worklist_by_site(database: Database, *, as_of: datetime) -> list[WorkItem]:
    """Every site's calls in one list, in the order a group makes them.

    The sites are read one at a time and then ranked together, so a group's list is one order
    and not three lists stapled to each other: the oldest broken promise anywhere comes first.
    """

    items: list[WorkItem] = []
    for facility in repositories.facilities.list_all(database):
        items.extend(worklist_for(database, facility.id, as_of=as_of))
    return worklist(items)


def _on(item: WorkItem, site_code: str) -> WorkItem:
    """The same item, named with the site it belongs to."""

    return replace(item, site_code=site_code)


def _waiting_on_a_promise(database: Database, facility_id: str, *, today: date) -> set[str]:
    """The bills a promise holds back: open, and for a day that has not gone by."""

    return {
        row.invoice_id
        for row in repositories.promises.list_for_facility(database, facility_id)
        if row.state == "open" and row.promised_for >= today
    }


def _promise_items(database: Database, facility_id: str, *, today: date) -> list[WorkItem]:
    """The promises whose day passed and whose bill still owes something."""

    return [
        WorkItem(
            kind=PROMISE_PAST_ITS_DAY,
            carrier_id=row.carrier_id,
            subject=repositories.invoices.get(database, row.invoice_id).number,
            days=(today - row.promised_for).days,
            amount_cents=row.amount_cents,
            note=f"promised {row.promised_for.isoformat()}",
        )
        for row in past_their_day(database, facility_id, today=today)
    ]


def _dispute_items(database: Database, facility_id: str, *, as_of: datetime) -> list[WorkItem]:
    """The disputes still open on this site's bills, oldest first."""

    items: list[WorkItem] = []
    for dispute in repositories.disputes.list_open(database):
        invoice = repositories.invoices.get(database, dispute.invoice_id)
        if invoice.facility_id != facility_id:
            continue
        items.append(
            WorkItem(
                kind=DISPUTE,
                carrier_id=invoice.carrier_id,
                subject=invoice.number,
                days=max(0, (as_of - dispute.opened_at).days),
                amount_cents=outstanding_for(database, invoice, as_of=as_of),
                note=dispute.reason,
            )
        )
    return items


def _chase_items(
    database: Database, facility_id: str, *, as_of: datetime, skip: set[str]
) -> list[WorkItem]:
    """The bills that are late with no promise holding them back."""

    items: list[WorkItem] = []
    for invoice in repositories.invoices.list_for_facility(database, facility_id, status="issued"):
        if invoice.due_at is None or invoice.due_at >= as_of or invoice.id in skip:
            continue
        owed = outstanding_for(database, invoice, as_of=as_of)
        if not owed:
            continue
        items.append(
            WorkItem(
                kind=CHASE,
                carrier_id=invoice.carrier_id,
                subject=invoice.number,
                days=max(0, (as_of - invoice.due_at).days),
                amount_cents=owed,
                note="overdue",
            )
        )
    return items


def _limit_items(
    database: Database, facility_id: str, *, as_of: datetime, skip: set[str]
) -> tuple[list[WorkItem], set[str]]:
    """The accounts past their credit limit, with the bill that is waiting on the decision.

    A carrier over its limit is not a chase call: the money is not late because nobody asked,
    it is late because the site kept billing past what it said it would carry. The row names
    the oldest bill that is not already on the list for another reason, so the decision has a
    number attached to it.
    """

    items: list[WorkItem] = []
    named: set[str] = set()
    for row in over_the_limit(database):
        open_bills = [
            invoice
            for invoice in repositories.invoices.list_for_carrier(
                database, row.carrier_id, status="issued"
            )
            if invoice.facility_id == facility_id and invoice.id not in skip
        ]
        if not open_bills:
            continue
        oldest = min(open_bills, key=lambda invoice: (invoice.due_at or as_of, invoice.number))
        named.add(oldest.id)
        items.append(
            WorkItem(
                kind=OVER_LIMIT,
                carrier_id=row.carrier_id,
                subject=oldest.number,
                days=max(0, (as_of - oldest.due_at).days) if oldest.due_at else 0,
                amount_cents=row.outstanding_cents,
                note=_over_limit_note(row.limit_cents, row.outstanding_cents),
            )
        )
    return items, named
