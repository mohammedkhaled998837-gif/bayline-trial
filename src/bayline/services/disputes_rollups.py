"""What the open disputes add up to, and what accepting one would cost.

The roll-ups and the acceptance plan read the same open rows: a site chasing a carrier wants
the total it is arguing about, and the same site wants to know what turning the argument into
a credit note would do before it does it. They live together so both read the invoice the
same way.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from bayline.domain.disputes import CarrierDisputes, Dispute, DisputeMonth
from bayline.domain.invoicing import (
    Invoice,
)
from bayline.errors import validation_failure
from bayline.services.billing import outstanding_for
from bayline.services.clock import utc_now
from bayline.services.disputes import (
    _find_line,
    _invoice,
    list_open_disputes,
)
from bayline.store import repositories
from bayline.store.db import Database


@dataclass(frozen=True, slots=True)
class OpenDispute:
    """One open objection with everything a sheet about it prints.

    A dispute knows the invoice and the reason; a sheet also needs the number an
    operator reads, who is contesting it, how much is being contested and how long
    it has been sitting there. Those are worked out once, here, so the table, the
    JSON, the page and the CSV cannot disagree about the same dispute.
    """

    dispute: Dispute
    invoice_number: str
    carrier_id: str
    carrier_name: str
    facility_id: str
    facility_name: str
    contested_cents: int
    days_open: int


def open_disputes(
    database: Database,
    *,
    carrier_id: str | None = None,
    facility_id: str | None = None,
    as_of: datetime | None = None,
) -> list[OpenDispute]:
    """The open disputes as the rows a sheet is built from, oldest first.

    ``as_of`` is the day the age is counted to, so a sheet printed for a morning
    meeting says how long each objection had been waiting that morning rather than
    how long it has waited since.
    """

    moment = as_of or utc_now()
    rows: list[OpenDispute] = []
    for dispute in list_open_disputes(database, carrier_id=carrier_id, facility_id=facility_id):
        invoice = _invoice(database, dispute)
        carrier = repositories.carriers.get(database, invoice.carrier_id)
        facility = repositories.facilities.get(database, invoice.facility_id)
        rows.append(
            OpenDispute(
                dispute=dispute,
                invoice_number=invoice.number,
                carrier_id=carrier.id,
                carrier_name=carrier.name,
                facility_id=facility.id,
                facility_name=facility.name,
                contested_cents=contested_cents(database, dispute),
                days_open=max((moment - dispute.opened_at).days, 0),
            )
        )
    return rows


@dataclass(slots=True)
class _CarrierTotal:
    """The running total one carrier's open objections are added into."""

    name: str
    open_count: int = 0
    contested_cents: int = 0
    oldest_days: int = 0


def disputes_by_carrier(rows: list[OpenDispute]) -> list[CarrierDisputes]:
    """Roll the open objections up per carrier, the account with the most money first.

    The rows are the ones `open_disputes` already worked out, so the roll-up and the sheet
    cannot count a different set of objections or contest a different amount. A carrier whose
    objections are all one line still gets its row, because a small objection nobody answers
    is the one that turns into a chargeback.
    """

    totals: dict[str, _CarrierTotal] = {}
    for row in rows:
        total = totals.setdefault(row.carrier_id, _CarrierTotal(name=row.carrier_name))
        total.open_count += 1
        total.contested_cents += row.contested_cents
        total.oldest_days = max(total.oldest_days, row.days_open)
    return sorted(
        (
            CarrierDisputes(
                carrier_id=carrier_id,
                name=total.name,
                open_count=total.open_count,
                contested_cents=total.contested_cents,
                oldest_days=total.oldest_days,
            )
            for carrier_id, total in totals.items()
        ),
        key=lambda row: (-row.contested_cents, row.name),
    )


def disputes_by_month(rows: list[OpenDispute], *, zone: str) -> list[DisputeMonth]:
    """Roll the open objections up by the month they were raised in, oldest month first.

    The month is the month the objection was raised in the site's own clock, because that is
    the month the office that has to answer it works in. An old month with money still
    contested is the one that needs an answer.
    """

    site_zone = ZoneInfo(zone)
    totals: dict[date, _MonthTotal] = {}
    for row in rows:
        key = row.dispute.opened_at.astimezone(site_zone).date().replace(day=1)
        total = totals.setdefault(key, _MonthTotal())
        total.open_count += 1
        total.contested_cents += row.contested_cents
        total.oldest_days = max(total.oldest_days, row.days_open)
    return [
        DisputeMonth(
            month_start=key,
            open_count=total.open_count,
            contested_cents=total.contested_cents,
            oldest_days=total.oldest_days,
        )
        for key, total in sorted(totals.items())
    ]


@dataclass(slots=True)
class _MonthTotal:
    """The running total one month's open objections are added into."""

    open_count: int = 0
    contested_cents: int = 0
    oldest_days: int = 0


def contested_cents(database: Database, dispute: Dispute) -> int:
    """How much money the objection is about.

    A dispute on a whole invoice contests what the invoice billed; one on a single
    line contests that line. The figure is read from the invoice rather than stored
    on the dispute, because a draft invoice can still be corrected while the
    objection is open.
    """

    invoice = _invoice(database, dispute)
    if dispute.invoice_line_id is None:
        return invoice.subtotal_cents
    return _find_line(invoice.lines, dispute.invoice_line_id).amount_cents


@dataclass(frozen=True, slots=True)
class AcceptPlan:
    """What accepting an objection would do to the money, before it is recorded.

    The credit is checked against the contested amount with the same comparison the write
    makes, and the balance after is read from the invoice, so a preview cannot promise a
    credit the command would refuse or a balance the invoice screen would not show.
    """

    dispute: Dispute
    invoice: Invoice
    contested_cents: int
    credit_cents: int
    owed_after_cents: int
    reopens: bool

    @property
    def clears_the_contested_amount(self) -> bool:
        """Whether the credit covers everything that was contested."""

        return self.credit_cents >= self.contested_cents


def plan_acceptance(database: Database, dispute_id: str, *, credit_cents: int) -> AcceptPlan:
    """Work out what accepting a dispute would leave owing, without recording it."""

    dispute = repositories.disputes.get(database, dispute_id)
    invoice = _invoice(database, dispute)
    contested = contested_cents(database, dispute)
    if credit_cents > contested:
        raise validation_failure(
            "credit_cents",
            f"must not exceed the contested amount of {contested} cents",
        )
    if credit_cents < 0:
        raise validation_failure("credit_cents", "must not be negative")
    owed = outstanding_for(database, invoice)
    return AcceptPlan(
        dispute=dispute,
        invoice=invoice,
        contested_cents=contested,
        credit_cents=credit_cents,
        owed_after_cents=max(owed - credit_cents, 0),
        reopens=invoice.status == "paid" and owed - credit_cents > 0,
    )
