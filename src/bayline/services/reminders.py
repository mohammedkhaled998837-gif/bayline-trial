"""Which carriers are late, and by how much.

The aging report answers "how old is the money" for one facility. An operator
who wants to chase it needs the same fact the other way round: per carrier, the
invoices that are past their due date and what each still owes after credits and
receipts. That is this service, and the reminder letter is its only reader.
"""

from __future__ import annotations

from datetime import date, datetime

from bayline.domain.days import day_of
from bayline.domain.promises import holds_the_letter
from bayline.domain.reminders import Reminder, ReminderLine
from bayline.services.billing import outstanding_cents
from bayline.services.carriers import carrier_outstanding, ceiling_in_force
from bayline.store import repositories
from bayline.store.db import Database


def overdue_reminders(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    carrier_id: str | None = None,
    min_days_late: int = 0,
    honour_promises: bool = True,
) -> list[Reminder]:
    """Every carrier with money past due at a facility, by carrier code.

    ``carrier_id`` writes one letter instead of a batch, which is what a call about one
    account needs. ``min_days_late`` holds back the accounts whose oldest bill is not late
    enough yet: a site that chases on the tenth day does not want the list on the first.

    An invoice a carrier promised to pay, for a day the letter has not reached, is held back
    unless ``honour_promises`` is turned off: the site said it would wait, and a letter that
    goes out anyway says otherwise.
    """

    facility = repositories.facilities.get(database, facility_id)
    day = day_of(as_of, facility.timezone)
    grouped: dict[str, list[ReminderLine]] = {}
    for invoice in repositories.invoices.list_for_facility(database, facility_id, status="issued"):
        if invoice.due_at is None or invoice.due_at >= as_of:
            continue
        outstanding = outstanding_cents(database, invoice.id, as_of=as_of)
        if not outstanding:
            continue
        if honour_promises and _promised(database, invoice.id, day=day):
            continue
        grouped.setdefault(invoice.carrier_id, []).append(
            ReminderLine(
                number=invoice.number,
                due_at=invoice.due_at,
                days_late=max(0, (as_of - invoice.due_at).days),
                outstanding_cents=outstanding,
                promised_for=_last_promise(database, invoice.id, day=day),
            )
        )
    reminders = [
        Reminder(
            carrier=repositories.carriers.get(database, owed_by),
            lines=tuple(sorted(rows, key=lambda row: (row.due_at, row.number))),
            account_owed_cents=carrier_outstanding(database, owed_by, as_of=as_of),
            limit_cents=ceiling_in_force(
                database, repositories.carriers.get(database, owed_by), as_of=as_of
            ),
        )
        for owed_by, rows in grouped.items()
        if carrier_id is None or owed_by == carrier_id
    ]
    return sorted(
        (reminder for reminder in reminders if reminder.oldest_days_late >= min_days_late),
        key=lambda reminder: reminder.carrier.code,
    )


def _promised(database: Database, invoice_id: str, *, day: date) -> bool:
    """Whether a promise the carrier gave holds this invoice back from the letter.

    The letter's day is read in the site's own clock, the same day the promise was recorded
    against, so a promise for the first of the month holds a letter dated the first.
    """

    return any(
        holds_the_letter(promise, as_of=day)
        for promise in repositories.promises.list_for_invoice(database, invoice_id)
    )


def _last_promise(database: Database, invoice_id: str, *, day: date) -> date | None:
    """The last day the carrier said it would pay, when that day is behind the letter.

    A promise for a day still ahead keeps the bill out of the letter entirely; one whose day
    has passed is the promise the carrier did not keep, and the letter names it so the call
    starts from that fact instead of from the due date alone.
    """

    days = [
        promise.promised_for
        for promise in repositories.promises.list_for_invoice(database, invoice_id)
        if promise.promised_for < day
    ]
    return max(days) if days else None
