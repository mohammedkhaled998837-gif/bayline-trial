"""Detention read per carrier, month by month.

A site chasing detention wants the bill split by who owes it, and the month is the month the
charge fell due. Kept apart from the site-wide detention roll-ups because this one is read by
the collections side rather than the yard.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.invoicing import Invoice, charged
from bayline.domain.reports_money_dates import month_start_of


@dataclass(frozen=True, slots=True)
class DetentionCarrierMonth:
    """One carrier's billed detention in one calendar month."""

    carrier_id: str
    month_start: date
    lines: int
    billable_minutes: int
    total_cents: int

    @property
    def period_start(self) -> date:
        """The day the month opens, the name every other roll-up row answers to."""

        return self.month_start


def detention_carrier_months(
    *,
    invoices: list[Invoice],
    departures: dict[str, datetime],
    zone: str,
) -> list[DetentionCarrierMonth]:
    """Billed detention per carrier per month, in carrier and month order.

    A site that bills several carriers wants to see who owes the month, so the two cuts are
    read together: the carrier for who, the month for when. The loop is the one the week and
    month cuts use, so a carrier's months add up to the same money the month total shows.
    """

    totals: dict[tuple[str, date], list[int]] = {}
    for invoice in invoices:
        if not charged(invoice):
            continue
        for line in invoice.lines:
            left_at = departures.get(line.appointment_id or "")
            month = month_start_of(left_at or invoice.period_start, zone)
            entry = totals.setdefault((invoice.carrier_id, month), [0, 0, 0])
            entry[0] += 1
            entry[1] += line.quantity_minutes
            entry[2] += line.amount_cents
    return [
        DetentionCarrierMonth(
            carrier_id=carrier_id,
            month_start=month,
            lines=values[0],
            billable_minutes=values[1],
            total_cents=values[2],
        )
        for (carrier_id, month), values in sorted(totals.items())
    ]
