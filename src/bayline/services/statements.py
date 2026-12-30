"""Statement use case: load a carrier's invoices and credits, then let the domain total them."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from bayline.domain.credits import CreditNote
from bayline.domain.facilities import Facility
from bayline.domain.payments import Payment
from bayline.domain.refunds import Refund
from bayline.domain.statements import (
    Statement,
    build_statement,
)
from bayline.domain.statements_periods import (
    StatementMonth,
    StatementWeek,
    statement_months,
    statement_quarters,
    statement_weeks,
)
from bayline.domain.write_offs import WriteOff
from bayline.services.carriers import ceiling_in_force
from bayline.services.payments_receipts import unapplied_receipts
from bayline.store import repositories
from bayline.store.db import Database


def held_for(database: Database, carrier_id: str, facilities: list[Facility]) -> int:
    """What one carrier has paid that no invoice used, across the facilities asked for."""

    return held(database, facilities, carrier_id=carrier_id)


def held(database: Database, facilities: list[Facility], *, carrier_id: str | None = None) -> int:
    """Money held on account at these facilities, for one carrier or for all of them.

    The period does not apply: this is a holding rather than a movement, so it is
    what the accounts hold today, and it never enters a balance. Every caller asks
    the same remainder rule, so a site's figure and a carrier's figure agree.
    """

    wanted = {facility.id for facility in facilities}
    return sum(
        left
        for receipt, left in unapplied_receipts(database, carrier_id=carrier_id)
        if receipt.facility_id in wanted
    )


def held_for_carrier(database: Database, carrier_id: str) -> int:
    """What one carrier has paid that no invoice has used, at every facility.

    The question `invoice show` asks when a carrier calls about a bill that its own
    overpayment would settle: the money is there, and nobody has applied it.
    """

    return held_for(database, carrier_id, repositories.facilities.list_all(database))


def _held_in_window(
    database: Database,
    carrier_id: str,
    facilities: list[Facility],
    *,
    start: datetime,
    end: datetime,
) -> list[Payment]:
    """Money a receipt still holds, on receipts that arrived inside the period.

    They belong on the page as memos so the carrier can find its cheque, and never in the
    balance, because nothing was charged with the money that is left. A receipt written for
    more than the bill it settled holds only the difference: printing the whole cheque there
    told a carrier that money it had already seen pay a bill was still unapplied.
    """

    wanted = {facility.id for facility in facilities}
    return [
        replace(receipt, amount_cents=left)
        for receipt, left in unapplied_receipts(database, carrier_id=carrier_id)
        if receipt.facility_id in wanted and left and start <= receipt.received_at < end
    ]


def carrier_statement_months(
    database: Database, carrier_id: str, *, start: datetime, end: datetime
) -> list[StatementMonth]:
    """One carrier's statement, month by month.

    The statement is built once, exactly as `report statement` builds it, and the months
    are a reading of its lines: the same movements, the same balances, cut at the calendar
    month in the site's clock. The last month's closing balance is the statement's own.
    """

    statement = carrier_statement(database, carrier_id, start=start, end=end)
    return statement_months(statement, _statement_zone(database, carrier_id))


def carrier_statement_quarters(
    database: Database, carrier_id: str, *, start: datetime, end: datetime
) -> list[StatementMonth]:
    """One carrier's statement, quarter by quarter.

    Built once, exactly as `report statement` builds it, and cut at the calendar quarter in
    the site's clock, so a quarter is the three months inside it rather than a second sum.
    """

    statement = carrier_statement(database, carrier_id, start=start, end=end)
    return statement_quarters(statement, _statement_zone(database, carrier_id))


def carrier_statement_weeks(
    database: Database, carrier_id: str, *, start: datetime, end: datetime
) -> list[StatementWeek]:
    """One carrier's statement, week by week.

    The statement is built once, exactly as `report statement` builds it, and the weeks are
    a reading of its lines: the same movements, the same balances, cut at the week boundary
    in the site's clock.
    """

    statement = carrier_statement(database, carrier_id, start=start, end=end)
    return statement_weeks(statement, _statement_zone(database, carrier_id))


def _statement_zone(database: Database, carrier_id: str) -> str:
    """The clock the periods are cut in: the site that billed the carrier, else UTC.

    A carrier can work several sites in different zones; the statement is the account, and
    the week it is cut into belongs to the site that raised the bills, which is where the
    office reading it sits.
    """

    for facility in repositories.facilities.list_all(database):
        if repositories.invoices.list_for_facility(database, facility.id, carrier_id=carrier_id):
            return facility.timezone
    return "UTC"


def carrier_statement(
    database: Database, carrier_id: str, *, start: datetime, end: datetime
) -> Statement:
    """What one carrier was billed, credited and paid over a period.

    A carrier can work several facilities, so the invoices come from each of
    them; a carrier that has never been billed gets an empty statement rather
    than an error, because "nothing owed" is an answer.
    """

    carrier = repositories.carriers.get(database, carrier_id)
    facilities = repositories.facilities.list_all(database)
    invoices = [
        invoice
        for facility in facilities
        for invoice in repositories.invoices.list_for_facility(
            database, facility.id, carrier_id=carrier_id
        )
    ]
    notes: list[CreditNote] = [
        note
        for facility in facilities
        for note in repositories.credit_notes.list_for_facility(database, facility.id)
        if note.carrier_id == carrier_id
    ]
    # The statement counts money charged to invoices, so a receipt enters it at the
    # amount it was applied by. Money that arrived and has not been applied yet is
    # not against any invoice; `payment unapplied` is where it is reported.
    receipts: list[Payment] = [
        replace(
            receipt,
            amount_cents=repositories.payment_allocations.allocated_total_cents(
                database, receipt.id
            ),
        )
        for facility in facilities
        for receipt in repositories.payments.list_for_facility(database, facility.id)
        if receipt.carrier_id == carrier_id
        and repositories.payment_allocations.allocated_total_cents(database, receipt.id) > 0
    ]
    # Same rule on the way out: a refund of money that was applied to an invoice is
    # that invoice's money coming back, so it belongs on the statement. A refund of
    # money that arrived and sat on a receipt never touched an invoice, and counting
    # it would charge the carrier for a bill it already settled.
    refunds: list[Refund] = [
        refund
        for facility in facilities
        for refund in repositories.refunds.list_for_facility(database, facility.id)
        if refund.carrier_id == carrier_id and refund.payment_id is None
    ]
    write_offs = _write_offs_for(database, carrier_id, facilities)
    return build_statement(
        carrier_id=carrier_id,
        invoices=invoices,
        notes=notes,
        receipts=receipts,
        refunds=refunds,
        start=start,
        end=end,
        on_account_cents=held_for(database, carrier_id, facilities),
        held=_held_in_window(database, carrier_id, facilities, start=start, end=end),
        write_offs=write_offs,
        limit_cents=ceiling_in_force(database, carrier, as_of=end),
    )


def _write_offs_for(
    database: Database, carrier_id: str, facilities: list[Facility]
) -> list[WriteOff]:
    """Every amount the site stopped carrying for this carrier, across its sites."""

    return [
        write_off
        for facility in facilities
        for write_off in repositories.write_offs.list_for_facility(database, facility.id)
        if write_off.carrier_id == carrier_id
    ]
