"""Aging and refund rollups: the same outstanding money, cut by age and by period."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.invoicing import Invoice
from bayline.domain.invoicing_terms import issued_by
from bayline.domain.reports_money import (
    AGING_BUCKETS,
)


@dataclass(frozen=True, slots=True)
class AgingBucket:
    """Invoices outstanding inside one age band."""

    label: str
    invoice_count: int
    total_cents: int
    # The part of this band a carrier has promised to pay on a day that has not passed. It
    # is inside the outstanding figure, not beside it: the money is still owed, and what the
    # column says is how much of it the site is waiting on a date for.
    promised_cents: int = 0


def months_back(first_of_month: date, steps: int) -> tuple[int, int]:
    """The year and month ``steps`` calendar months before the first of a month."""

    index = first_of_month.year * 12 + (first_of_month.month - 1) - steps
    return index // 12, index % 12 + 1


@dataclass(frozen=True, slots=True)
class AgingMonth:
    """One month end's age bands, so a site can see whether its money is getting older.

    The four figures are the same four buckets the aging report prints, read at the last
    instant of that month. A site whose total is flat but whose oldest band keeps growing is
    owed the same money by people who are paying more slowly, and that is the question this
    row answers.
    """

    month_end: date
    bands: tuple[int, int, int, int]

    @property
    def total_cents(self) -> int:
        """What was outstanding at that month end."""

        return sum(self.bands)

    @property
    def oldest_cents(self) -> int:
        """The part that had been unpaid for more than ninety days."""

        return self.bands[-1]


def invoice_aging(
    *,
    invoices: list[Invoice],
    as_of: datetime,
    outstanding: dict[str, int] | None = None,
    promised: dict[str, int] | None = None,
) -> list[AgingBucket]:
    """Outstanding issued invoices grouped by how long they have been unpaid.

    ``outstanding`` maps an invoice id to what is still owed on it, as
    :func:`bayline.domain.invoicing.outstanding_cents` answers it. The bucket
    reports that number rather than the invoice's total, so credits and receipts
    recorded after the invoice went out both lower it. An invoice with no entry
    is reported at its total, which is what a caller that knows nothing about
    payments gets.
    """

    labels = ("0-30 days", "31-60 days", "61-90 days", "90+ days")
    counts = dict.fromkeys(labels, 0)
    totals = dict.fromkeys(labels, 0)
    promised_totals = dict.fromkeys(labels, 0)
    owed = outstanding or {}
    promised_by_invoice = promised or {}
    for invoice in invoices:
        issued_at = issued_by(invoice, as_of)
        if invoice.status != "issued" or issued_at is None:
            continue
        age_days = max(0, (as_of - issued_at).days)
        label = labels[_bucket_index(age_days)]
        counts[label] += 1
        totals[label] += owed.get(invoice.id, invoice.total_cents)
        promised_totals[label] += promised_by_invoice.get(invoice.id, 0)
    return [
        AgingBucket(
            label=label,
            invoice_count=counts[label],
            total_cents=totals[label],
            promised_cents=promised_totals[label],
        )
        for label in labels
    ]


@dataclass(frozen=True, slots=True)
class CarrierAging:
    """One carrier's outstanding invoices, in the same age bands the site uses."""

    carrier_id: str
    buckets: tuple[AgingBucket, ...]

    @property
    def total_cents(self) -> int:
        """Everything this carrier still owes, across the bands."""

        return sum(bucket.total_cents for bucket in self.buckets)

    @property
    def oldest_label(self) -> str:
        """The oldest band this carrier has money in, or the first band when it has none."""

        for bucket in reversed(self.buckets):
            if bucket.total_cents:
                return bucket.label
        return self.buckets[0].label if self.buckets else ""


def aging_by_carrier(
    *,
    invoices: list[Invoice],
    as_of: datetime,
    outstanding: dict[str, int] | None = None,
    promised: dict[str, int] | None = None,
) -> list[CarrierAging]:
    """The aging buckets asked per carrier, worst debt first.

    The site report answers "how old is the money"; this answers "whose money is old",
    which is the question a chase list starts from. Each carrier's bands are the same
    bands and the same arithmetic - ``invoice_aging`` over that carrier's invoices - so a
    band total here cannot differ from the site report for the same invoice.
    """

    grouped: dict[str, list[Invoice]] = {}
    for invoice in invoices:
        grouped.setdefault(invoice.carrier_id, []).append(invoice)
    rolled = [
        CarrierAging(
            carrier_id=carrier_id,
            buckets=tuple(
                invoice_aging(
                    invoices=rows,
                    as_of=as_of,
                    outstanding=outstanding,
                    promised=promised,
                )
            ),
        )
        for carrier_id, rows in grouped.items()
    ]
    return sorted(rolled, key=lambda carrier: (-carrier.total_cents, carrier.carrier_id))


def _bucket_index(age_days: int) -> int:
    for index, (low, high) in enumerate(AGING_BUCKETS):
        if age_days >= low and (high is None or age_days <= high):
            return index
    return len(AGING_BUCKETS) - 1
