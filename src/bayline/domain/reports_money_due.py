"""The due calendar: what falls due, read month by month or rolled up per carrier.

A due row is one invoice with its date; the two views of it answer the questions a site asks
of the forward window, which is how much money is expected and who owes it. They live apart
from the other money rows because they are the only ones read forward rather than back.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bayline.domain.invoicing import Invoice, charged
from bayline.domain.reports_money_dates import month_start_of


@dataclass(frozen=True, slots=True)
class DueRow:
    """One invoice that falls due inside the window a report asked about.

    ``days_until`` is how many days the office still has, not how late anybody is,
    so it is never negative: an invoice that is already past its date belongs to
    the late report instead.
    """

    invoice_id: str
    number: str
    carrier_id: str
    due_at: datetime
    days_until: int
    outstanding_cents: int


@dataclass(frozen=True, slots=True)
class DueMonth:
    """What falls due in one calendar month, added up.

    A forward window that runs past the end of the month is a forecast, and a forecast is
    read month by month: how much money is expected in the rest of this one, and how much
    the next. The rows are the ones the due calendar prints, gathered by the month of the
    day they fall due, in the site's clock.
    """

    month_start: date
    invoices: int
    due_cents: int

    @property
    def period_start(self) -> date:
        """The day the month opens, the name every other roll-up row answers to."""

        return self.month_start


def due_by_month(*, rows: list[DueRow], zone: str) -> list[DueMonth]:
    """Group the due calendar by the month each invoice falls due in, oldest first.

    ``rows`` is what `report due` prints, so the forecast and the calling sheet cannot
    disagree about an invoice: one adds up the other.
    """

    counts: dict[date, int] = {}
    totals: dict[date, int] = {}
    for row in rows:
        month = month_start_of(row.due_at, zone)
        counts[month] = counts.get(month, 0) + 1
        totals[month] = totals.get(month, 0) + row.outstanding_cents
    return [
        DueMonth(month_start=month, invoices=count, due_cents=totals[month])
        for month, count in sorted(counts.items())
    ]


def due_calendar(
    *,
    invoices: list[Invoice],
    as_of: datetime,
    within_days: int,
    outstanding: dict[str, int] | None = None,
) -> list[DueRow]:
    """Issued invoices falling due between ``as_of`` and ``within_days`` from it.

    The late report is the same invoices seen backwards. This is the forward view,
    so a carrier can be called before the date rather than after it. An invoice due
    today is in the window; one that fell due yesterday is not, because chasing it
    is the late report's job and listing it twice invites two phone calls.

    ``outstanding`` maps an invoice id to what it still owes, as
    :func:`bayline.services.billing.outstanding_for` answers it. A caller that knows
    nothing about payments gets the invoice total, and an invoice nothing is owed on
    drops off the calendar rather than showing as a zero row.
    """

    owed = outstanding or {}
    horizon = as_of + timedelta(days=within_days)
    rows: list[DueRow] = []
    for invoice in invoices:
        if not charged(invoice) or invoice.due_at is None:
            continue
        if invoice.due_at < as_of or invoice.due_at > horizon:
            continue
        amount = owed.get(invoice.id, invoice.total_cents)
        if not amount:
            continue
        rows.append(
            DueRow(
                invoice_id=invoice.id,
                number=invoice.number,
                carrier_id=invoice.carrier_id,
                due_at=invoice.due_at,
                days_until=(invoice.due_at - as_of).days,
                outstanding_cents=amount,
            )
        )
    return sorted(rows, key=lambda row: (row.due_at, row.number))


@dataclass(frozen=True, slots=True)
class DueCarrier:
    """What one carrier has falling due inside the window."""

    carrier_id: str
    invoices: int
    total_cents: int
    soonest_days_until: int


def due_by_carrier(*, rows: list[DueRow]) -> list[DueCarrier]:
    """The due list rolled up per carrier, the one with the nearest date first.

    A site calling five carriers does not want a hundred rows; it wants to know who owes
    the most and who is due first. The rows are the same rows the detail table prints,
    so the two views cannot total differently.
    """

    grouped: dict[str, list[DueRow]] = {}
    for row in rows:
        grouped.setdefault(row.carrier_id, []).append(row)
    rolled = [
        DueCarrier(
            carrier_id=carrier_id,
            invoices=len(carrier_rows),
            total_cents=sum(row.outstanding_cents for row in carrier_rows),
            soonest_days_until=min(row.days_until for row in carrier_rows),
        )
        for carrier_id, carrier_rows in grouped.items()
    ]
    return sorted(rolled, key=lambda carrier: (carrier.soonest_days_until, -carrier.total_cents))
