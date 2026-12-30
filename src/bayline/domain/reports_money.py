"""The money-shaped reports: how old what is owed is, and what detention billed.

These are the pure functions behind the aging table, the detention summary and the
cash report. They take rows and return rows, so they live here with no database in
sight; the operational reports stay in ``bayline.domain.reports``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

AGING_BUCKETS = ((0, 30), (31, 60), (61, 90), (91, None))


@dataclass(frozen=True, slots=True)
class InvoiceCarrier:
    """What one carrier was billed at a site, and what of it is still owed.

    The count and the total are the invoices raised for that carrier that were not voided; the
    outstanding figure is what those same invoices still owe today, from the one reader every
    screen uses, so the roll-up and the invoice list cannot disagree.
    """

    carrier_id: str
    name: str
    invoice_count: int
    billed_cents: int
    outstanding_cents: int

    @property
    def settled_cents(self) -> int:
        """How much of what was billed has been paid or credited away."""

        return self.billed_cents - self.outstanding_cents


@dataclass(frozen=True, slots=True)
class InvoiceMonth:
    """One month of billing at a site: what was raised, and what of it is still owed.

    The count and the total are the invoices issued in that month; the outstanding figure is
    what those same invoices still owe today, so a month whose bills were all paid reads as
    billed money with nothing left on it rather than as an empty month.
    """

    month_start: date
    invoice_count: int
    billed_cents: int
    outstanding_cents: int

    @property
    def settled_cents(self) -> int:
        """How much of the month's billing has been paid or credited away."""

        return self.billed_cents - self.outstanding_cents


@dataclass(frozen=True, slots=True)
class CashRow:
    """One cash movement in a period, and how much of it has been applied.

    A receipt is cash whether or not an invoice has been charged with it, so the
    report shows both: what came in, and what is still waiting for an invoice. A
    refund is the same report going the other way, and ``kind`` is what tells the
    two apart; a refund has nothing to apply, so both of its figures are zero.
    """

    payment_id: str
    kind: str
    carrier_id: str
    reference: str
    received_at: datetime
    amount_cents: int
    applied_cents: int
    unapplied_cents: int


@dataclass(frozen=True, slots=True)
class CarrierReconciliation:
    """One carrier's cash over a period: what came in, what went back, what is held.

    ``net_cents`` is the money that actually moved, which is the figure a bank
    statement is checked against. ``held_cents`` is the part of this period's
    receipts that still waits for an invoice, so a bookkeeper can see why the net
    does not equal what the invoices were settled by.
    """

    carrier_id: str
    receipts_cents: int
    refunds_cents: int
    held_cents: int

    @property
    def net_cents(self) -> int:
        """What the period did to the bank account: money in, less money out."""

        return self.receipts_cents - self.refunds_cents


@dataclass(frozen=True, slots=True)
class HeldRow:
    """One receipt still holding money, and how long it has been held.

    A cheque nobody applied is the office's own mistake, not the carrier's, and the
    age is what turns a list into a queue: the oldest is the one to chase first.
    """

    receipt_id: str
    carrier_id: str
    facility_id: str
    reference: str
    received_at: datetime
    held_cents: int
    age_days: int

    @property
    def stale(self) -> bool:
        """Report whether the money has been held longer than a month."""

        return self.age_days > STALE_AFTER_DAYS


# A holding older than this is worth a look: a month is long enough for a cheque to
# have found an invoice, and short enough that a carrier has not forgotten it.
STALE_AFTER_DAYS = 30


@dataclass(frozen=True, slots=True)
class DriftRow:
    """One carrier's statement against the invoices behind it.

    The statement is what the carrier is sent and the invoices are what the office
    reads; both answer "what does this account owe", so a difference is a disagreement
    the carrier would find before the office does.
    """

    carrier_id: str
    statement_cents: int
    invoices_cents: int

    @property
    def difference_cents(self) -> int:
        """How far the page is from the invoices; zero when they agree."""

        return self.statement_cents - self.invoices_cents

    @property
    def agrees(self) -> bool:
        """Report whether the two surfaces say the same thing."""

        return self.difference_cents == 0


@dataclass(frozen=True, slots=True)
class WeekSlice:
    """One week of a site's cash: what came in, what went back, what is still held.

    The week starts on the Monday of the site's own clock, because a site's week is
    the week its staff work, not the week a UTC timestamp falls in.
    """

    week_start: date
    receipts_cents: int
    refunds_cents: int
    held_cents: int

    @property
    def net_cents(self) -> int:
        """What the week did to the bank: money in, less money out."""

        return self.receipts_cents - self.refunds_cents


def reconcile(*, rows: list[CashRow]) -> list[CarrierReconciliation]:
    """Total a period's cash rows per carrier, oldest carrier code first.

    One rule for the net: receipts less refunds, nothing else. The rows are the
    same rows `report cash` prints, so the two cannot disagree about a period.
    """

    totals: dict[str, list[int]] = {}
    for row in rows:
        bucket = totals.setdefault(row.carrier_id, [0, 0, 0])
        if row.kind == "refund":
            bucket[1] += row.amount_cents
            continue
        bucket[0] += row.amount_cents
        bucket[2] += row.unapplied_cents
    return [
        CarrierReconciliation(
            carrier_id=carrier_id,
            receipts_cents=figures[0],
            refunds_cents=figures[1],
            held_cents=figures[2],
        )
        for carrier_id, figures in sorted(totals.items())
    ]
