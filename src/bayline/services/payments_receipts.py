"""Reading a receipt: its trail, what is unapplied, what is held, and its remittance.

The readers behind `payment show`, `payment unapplied`, `report held` and the remittance
page. They compute nothing the money rules do not already say.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.held_money import HeldByCarrier, HeldMonth
from bayline.domain.held_money import held_by_carrier as held_by_carrier_rows
from bayline.domain.held_money import held_by_month as held_by_month_rows
from bayline.domain.payments import Payment, received_within, unallocated_cents
from bayline.domain.receipt_history import ReceiptEntry, receipt_history
from bayline.domain.remittance import Remittance, RemittanceLine, remittance
from bayline.services.billing import outstanding_for
from bayline.services.clock import utc_now
from bayline.services.payments import allocations_for_payment
from bayline.store import repositories
from bayline.store.db import Database


def trail_for_receipt(database: Database, payment_id: str) -> list[ReceiptEntry]:
    """Everything that happened to one receipt, oldest first."""

    receipt = repositories.payments.get(database, payment_id)
    return receipt_history(
        receipt=receipt,
        allocations=repositories.payment_allocations.dated_for_payment(database, payment_id),
        refunds=repositories.refunds.list_for_payment(database, payment_id),
    )


def unapplied_receipts(
    database: Database, *, carrier_id: str | None = None, facility_id: str | None = None
) -> list[tuple[Payment, int]]:
    """Every receipt that still holds money, oldest first, with what is left on it.

    This is the cash a site is holding without a matching invoice: either a cheque
    written for more than was owed, or money recorded before anyone decided which
    invoices it settles. Until it is allocated it pays nothing. ``carrier_id``
    narrows it to one carrier, which is the question a bookkeeper chasing a single
    account is actually asking.
    """

    holding: list[tuple[Payment, int]] = []
    for receipt in repositories.payments.list_all(database):
        if carrier_id is not None and receipt.carrier_id != carrier_id:
            continue
        if facility_id is not None and receipt.facility_id != facility_id:
            continue
        allocated = repositories.payment_allocations.allocated_total_cents(database, receipt.id)
        refunded = repositories.refunds.refunded_from_receipt_cents(database, receipt.id)
        left = unallocated_cents(receipt, allocated_cents=allocated, refunded_cents=refunded)
        if left > 0:
            holding.append((receipt, left))
    return holding


def held_by_carrier(
    database: Database,
    *,
    facility_id: str | None = None,
    carrier_id: str | None = None,
    as_of: datetime | None = None,
) -> list[HeldByCarrier]:
    """What each carrier is holding with the site, read from the unapplied receipts.

    The rows come from ``unapplied_receipts``, the reader `payment unapplied` prints, so
    the roll-up and the list cannot disagree about whose money is held. ``as_of`` is the
    day the ages are counted to; it defaults to now, which is what a bookkeeper asking
    today means.
    """

    moment = as_of or utc_now()
    holding = unapplied_receipts(database, carrier_id=carrier_id, facility_id=facility_id)
    carriers = repositories.carriers.list_all(database)
    return held_by_carrier_rows(
        holding=holding,
        names={carrier.id: carrier.name for carrier in carriers},
        zone=_site_zone(database, holding, facility_id),
        as_of=moment,
    )


def held_by_month(
    database: Database,
    *,
    facility_id: str | None = None,
    carrier_id: str | None = None,
    as_of: datetime | None = None,
) -> list[HeldMonth]:
    """What the site is holding, cut by the month the money arrived.

    The rows come from ``unapplied_receipts``, the reader `payment unapplied` prints, so
    the month cut and the list cannot disagree about whose money is held or how much.
    """

    moment = as_of or utc_now()
    holding = unapplied_receipts(database, carrier_id=carrier_id, facility_id=facility_id)
    return held_by_month_rows(
        holding=holding,
        zone=_site_zone(database, holding, facility_id),
        as_of=moment,
    )


def _site_zone(
    database: Database, holding: list[tuple[Payment, int]], facility_id: str | None
) -> str:
    """The clock the ages are counted in: the site's, or the first holding site's."""

    if facility_id is not None:
        return repositories.facilities.get(database, facility_id).timezone
    if holding:
        return repositories.facilities.get(database, holding[0][0].facility_id).timezone
    return "UTC"


def remittance_for(database: Database, payment_id: str) -> Remittance:
    """One receipt as a remittance advice: what it settled, and what it left.

    The applied figures come from the stored allocations rather than from the
    invoices' totals, because a payment can settle part of a bill. What each invoice
    still owes is read at the moment the advice is produced, so a carrier comparing
    it with a later statement sees why the balance moved.
    """

    receipt = repositories.payments.get(database, payment_id)
    lines: list[RemittanceLine] = []
    for invoice_id, applied_cents in allocations_for_payment(database, payment_id):
        invoice = repositories.invoices.get(database, invoice_id)
        lines.append(
            RemittanceLine(
                number=invoice.number,
                invoice_total_cents=invoice.total_cents,
                applied_cents=applied_cents,
                still_owed_cents=outstanding_for(database, invoice),
            )
        )
    allocated = sum(applied for _, applied in allocations_for_payment(database, payment_id))
    refunded = repositories.refunds.refunded_from_receipt_cents(database, payment_id)
    return remittance(
        receipt=receipt,
        lines=lines,
        unapplied_cents=unallocated_cents(
            receipt, allocated_cents=allocated, refunded_cents=refunded
        ),
    )


def remittances_for_carrier(
    database: Database,
    facility_id: str,
    carrier_id: str,
    *,
    after: datetime | None = None,
    before: datetime | None = None,
) -> list[Remittance]:
    """Every receipt one carrier sent in a window, each built as its own advice.

    A carrier paying a month's bills does it in several cheques, so the question "what
    did I pay you in March" is answered receipt by receipt, with the invoices each one
    settled. Each advice is the same advice `payment remittance --id` prints, read
    through `remittance_for`, so the single receipt and the carrier's list cannot
    disagree about what a cheque settled.
    """

    repositories.facilities.get(database, facility_id)
    repositories.carriers.get(database, carrier_id)
    receipts = [
        receipt
        for receipt in repositories.payments.list_for_facility(database, facility_id)
        if receipt.carrier_id == carrier_id and received_within(receipt, after=after, before=before)
    ]
    return [remittance_for(database, receipt.id) for receipt in receipts]
