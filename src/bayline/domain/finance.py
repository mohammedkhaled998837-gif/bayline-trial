"""Late money: what an overdue invoice could be charged for being late.

The product bills detention; a carrier that pays late costs the site the same money
in a different way. This module answers the question a site asks before it decides
whether to charge for it: given a rate, a grace period and the day the answer is
wanted, how much is late and what would the charge be.

Nothing here writes a ledger row. A finance charge is a policy a site chooses, so the
number is offered, not posted, and `invoice pay` remains the only way money moves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.invoicing import Invoice
from bayline.domain.reports_money_dates import month_start_of
from bayline.money import percent_of

DAYS_PER_YEAR = 365


@dataclass(frozen=True, slots=True)
class LateInvoice:
    """One overdue invoice and what the charge on it would be."""

    invoice_id: str
    number: str
    carrier_id: str
    due_at: datetime
    days_late: int
    outstanding_cents: int
    charge_cents: int


@dataclass(frozen=True, slots=True)
class LateCharge:
    """Everything late for one carrier, with the charge added up."""

    carrier_id: str
    invoices: tuple[LateInvoice, ...]

    @property
    def outstanding_cents(self) -> int:
        """What the late invoices still owe between them."""

        return sum(invoice.outstanding_cents for invoice in self.invoices)

    @property
    def charge_cents(self) -> int:
        """What the carrier would be charged for being late."""

        return sum(invoice.charge_cents for invoice in self.invoices)

    @property
    def days_late(self) -> int:
        """The longest any one of the invoices has been late."""

        return max((invoice.days_late for invoice in self.invoices), default=0)


def charge_for_days(*, outstanding_cents: int, days_late: int, annual_basis_points: int) -> int:
    """The charge on one amount for one number of days at an annual rate.

    The rate is annual because that is how a late-payment term is written, and the
    day count is the simple one: what is owed, times the rate, times the days over a
    year. `money.percent_of` does the rounding, so the figure matches every other
    rate in the product.
    """

    if days_late <= 0 or outstanding_cents <= 0:
        return 0
    return percent_of(outstanding_cents * days_late, annual_basis_points) // DAYS_PER_YEAR


@dataclass(frozen=True, slots=True)
class LateMonth:
    """What is late by the calendar month the bills fell due in.

    A site chasing money asks two questions in one breath: who is late, and how far back
    the unpaid bills go. The month is the month the bill fell due, so a month that is
    still open is a month whose bills have only just come due, and the oldest month on the
    list is the one to worry about.
    """

    month_start: date
    invoices: int
    outstanding_cents: int
    charge_cents: int

    @property
    def period_start(self) -> date:
        """The day the month opens, the name every other roll-up row answers to."""

        return self.month_start


def late_by_month(*, rows: list[LateCharge], zone: str) -> list[LateMonth]:
    """Group the late invoices by the month they fell due in, oldest month first.

    ``rows`` is what `report late` prints, so the month cut and the carrier cut cannot count
    different invoices, and the charge follows the same rate the report was asked for.
    """

    counts: dict[date, int] = {}
    overdue: dict[date, int] = {}
    charges: dict[date, int] = {}
    for carrier in rows:
        for invoice in carrier.invoices:
            month = month_start_of(invoice.due_at, zone)
            counts[month] = counts.get(month, 0) + 1
            overdue[month] = overdue.get(month, 0) + invoice.outstanding_cents
            charges[month] = charges.get(month, 0) + invoice.charge_cents
    return [
        LateMonth(
            month_start=month,
            invoices=count,
            outstanding_cents=overdue[month],
            charge_cents=charges[month],
        )
        for month, count in sorted(counts.items())
    ]


def late_charges(
    *,
    invoices: list[Invoice],
    outstanding: dict[str, int],
    as_of: datetime,
    grace_days: int,
    annual_basis_points: int,
) -> list[LateCharge]:
    """Group the overdue invoices by carrier, with the charge on each.

    An invoice is late once its due date plus the grace period has passed, and the
    charge runs from the day it was due rather than from the end of the grace: the
    grace delays the decision, not the money.
    """

    by_carrier: dict[str, list[LateInvoice]] = {}
    for invoice in invoices:
        if invoice.due_at is None:
            continue
        owed = outstanding.get(invoice.id, 0)
        if owed <= 0:
            continue
        days_late = (as_of - invoice.due_at).days
        if days_late <= grace_days:
            continue
        by_carrier.setdefault(invoice.carrier_id, []).append(
            LateInvoice(
                invoice_id=invoice.id,
                number=invoice.number,
                carrier_id=invoice.carrier_id,
                due_at=invoice.due_at,
                days_late=days_late,
                outstanding_cents=owed,
                charge_cents=charge_for_days(
                    outstanding_cents=owed,
                    days_late=days_late,
                    annual_basis_points=annual_basis_points,
                ),
            )
        )
    return [
        LateCharge(
            carrier_id=carrier_id,
            invoices=tuple(sorted(items, key=lambda item: (-item.days_late, item.number))),
        )
        for carrier_id, items in sorted(by_carrier.items())
    ]
