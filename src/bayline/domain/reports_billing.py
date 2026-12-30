"""What a billing period raised: what each line billed, the tax, the credits, the misses.

The rows a site files with its books: the tax behind the bill, the credit notes it gave back,
the drafts nobody issued and the stays nobody billed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.credits import CreditNote
from bayline.domain.gate import Visit
from bayline.domain.invoicing import (
    Invoice,
    charged,
    stands,
)
from bayline.domain.reports_money_dates import month_start_of
from bayline.errors import validation_failure


@dataclass(frozen=True, slots=True)
class UnbilledVisit:
    """A finished stay that no invoice line was ever raised for."""

    trailer_number: str
    carrier_code: str
    departure_at: datetime
    dwell_minutes: int


@dataclass(frozen=True, slots=True)
class LineKindTotal:
    """What one kind of invoice line billed inside a window."""

    kind: str
    lines: int
    minutes: int
    amount_cents: int


@dataclass(frozen=True, slots=True)
class TaxSlice:
    """Sales tax billed in a window, with the subtotal it was charged on.

    A credit note takes back part of what was billed, and the tax inside it goes with it, so
    the figure a site files is the tax charged less the tax it gave back. Both are kept: a
    return that shows only the net cannot be checked against the invoices behind it.
    """

    invoices: int
    subtotal_cents: int
    tax_cents: int
    credited_tax_cents: int = 0

    @property
    def net_tax_cents(self) -> int:
        """The tax the site actually kept: what it charged less what it credited back."""

        return self.tax_cents - self.credited_tax_cents


@dataclass(frozen=True, slots=True)
class CreditReason:
    """What one reason for giving money back cost in a window."""

    reason: str
    notes: int
    amount_cents: int


@dataclass(frozen=True, slots=True)
class CreditRow:
    """One credit note as the credit report prints it."""

    number: str
    carrier_code: str
    invoice_number: str
    amount_cents: int
    tax_cents: int
    reason: str
    raised_at: datetime
    reversed_at: datetime | None


@dataclass(frozen=True, slots=True)
class StaleDraft:
    """A draft invoice that has sat unissued past the site's patience."""

    invoice_id: str
    number: str
    carrier_code: str
    period_start: datetime
    period_end: datetime
    total_cents: int
    age_days: int


def unbilled_visits(
    *,
    visits: list[Visit],
    billed_appointments: set[str],
    codes: dict[str, str],
    start: datetime,
    end: datetime,
) -> list[UnbilledVisit]:
    """Finished stays inside a window that no invoice line covers.

    The visit departed, the site did the work, and nothing was ever raised for it: the
    month's bill is short by exactly this. A visit with no appointment cannot be traced to
    a line at all, so it counts as unbilled rather than being quietly dropped.
    """

    found = [
        UnbilledVisit(
            trailer_number=visit.trailer_number,
            carrier_code=codes.get(visit.carrier_id, visit.carrier_id),
            departure_at=visit.departure_at,
            dwell_minutes=visit.dwell_minutes(as_of=visit.departure_at),
        )
        for visit in visits
        if not visit.is_open
        and visit.departure_at is not None
        and start <= visit.departure_at < end
        and (visit.appointment_id is None or visit.appointment_id not in billed_appointments)
    ]
    found.sort(key=lambda row: (row.departure_at, row.trailer_number))
    return found


def line_mix(*, invoices: list[Invoice], start: datetime, end: datetime) -> list[LineKindTotal]:
    """What each kind of invoice line billed inside a window.

    A site prices its detention terms without knowing how much of the bill the detention
    actually is. Void invoices are left out because they were never charged; a draft is
    left in, because the question is what the month will bill.
    """

    totals: dict[str, list[int]] = {}
    for invoice in invoices:
        if not stands(invoice):
            continue
        if invoice.period_start < start or invoice.period_end > end:
            continue
        for line in invoice.lines:
            bucket = totals.setdefault(line.kind, [0, 0, 0])
            bucket[0] += 1
            bucket[1] += line.quantity_minutes
            bucket[2] += line.amount_cents
    return [
        LineKindTotal(kind=kind, lines=figures[0], minutes=figures[1], amount_cents=figures[2])
        for kind, figures in sorted(totals.items())
    ]


def tax_billed(
    *,
    invoices: list[Invoice],
    start: datetime,
    end: datetime,
    notes: list[CreditNote] | None = None,
    raised_in_window: Callable[[CreditNote], bool] | None = None,
) -> TaxSlice:
    """Tax billed inside a window, taken from issued invoices only.

    A void invoice was never charged and a draft one has not been charged yet, so neither
    belongs in a filing figure. The period is the invoice's own billing period, not the day
    it happened to be issued.

    A credit note raised in the same window takes its share of the tax back with it, so it is
    netted off. A note the site reversed is not: the money came back to the bill, and the tax
    with it, which leaves the invoice's own figure standing.
    """

    billed = [
        invoice
        for invoice in invoices
        if charged(invoice) and invoice.period_start >= start and invoice.period_end <= end
    ]
    standing = {invoice.id for invoice in invoices if charged(invoice)}
    credited = 0
    for note in notes or []:
        if note.reversed_at is not None or note.invoice_id not in standing:
            continue
        if raised_in_window is not None and not raised_in_window(note):
            continue
        credited += note.tax_cents
    return TaxSlice(
        invoices=len(billed),
        subtotal_cents=sum(invoice.subtotal_cents for invoice in billed),
        tax_cents=sum(invoice.tax_cents for invoice in billed),
        credited_tax_cents=credited,
    )


def credits_by_reason(rows: list[CreditRow]) -> list[CreditReason]:
    """Credit notes totalled by the reason they were given, the costliest first.

    A reversed note still counts: it was given back in the month, and the reason it was
    given for is the thing being priced here.
    """

    totals: dict[str, list[int]] = {}
    for row in rows:
        bucket = totals.setdefault(row.reason, [0, 0])
        bucket[0] += 1
        bucket[1] += row.amount_cents + row.tax_cents
    return [
        CreditReason(reason=reason, notes=figures[0], amount_cents=figures[1])
        for reason, figures in sorted(totals.items(), key=lambda item: (-item[1][1], item[0]))
    ]


def credit_rows(
    *,
    notes: list[CreditNote],
    codes: dict[str, str],
    invoice_numbers: dict[str, str],
    start: datetime,
    end: datetime,
) -> list[CreditRow]:
    """Credit notes raised inside a window, earliest first.

    A reversed note stays on the list with the moment it was taken back, because the
    question a site asks is what was given away in the month, not what is still standing.
    """

    rows = [
        CreditRow(
            number=note.number,
            carrier_code=codes.get(note.carrier_id, note.carrier_id),
            invoice_number=invoice_numbers.get(note.invoice_id, note.invoice_id),
            amount_cents=note.amount_cents,
            tax_cents=note.tax_cents,
            reason=note.reason,
            raised_at=note.created_at,
            reversed_at=note.reversed_at,
        )
        for note in notes
        if start <= note.created_at < end
    ]
    rows.sort(key=lambda row: (row.raised_at, row.number))
    return rows


def stale_drafts(
    *, invoices: list[Invoice], codes: dict[str, str], as_of: datetime, days: int
) -> list[StaleDraft]:
    """Draft invoices older than ``days``, oldest first.

    A draft bills nothing. One that sits for a month is money the site has done the work
    for and never asked for, and it is invisible on every report that reads issued
    invoices, which is why it needs its own list.
    """

    if days < 0:
        raise validation_failure("days", "must not be negative")
    found: list[StaleDraft] = []
    for invoice in invoices:
        if invoice.status != "draft":
            continue
        age = (as_of - invoice.created_at).days
        if age < days:
            continue
        found.append(
            StaleDraft(
                invoice_id=invoice.id,
                number=invoice.number,
                carrier_code=codes.get(invoice.carrier_id, invoice.carrier_id),
                period_start=invoice.period_start,
                period_end=invoice.period_end,
                total_cents=invoice.total_cents,
                age_days=age,
            )
        )
    found.sort(key=lambda row: (-row.age_days, row.number))
    return found


@dataclass(frozen=True, slots=True)
class TaxMonth:
    """One month's sales tax: what was charged, what was credited and what is left to file."""

    month_start: date
    invoices: int
    subtotal_cents: int
    tax_cents: int
    credited_tax_cents: int

    @property
    def net_tax_cents(self) -> int:
        """The tax the site kept that month."""

        return self.tax_cents - self.credited_tax_cents


def tax_by_month(*, invoices: list[Invoice], notes: list[CreditNote], zone: str) -> list[TaxMonth]:
    """Tax billed month by month, each month netted against the credits raised in it.

    A month is the month the invoice billed for and the month the note was raised in, both
    read in the site's clock, because that is the month a return is filed for. A void invoice
    and a reversed note are left out by the same rules ``tax_billed`` applies.
    """

    billed: dict[date, list[Invoice]] = {}
    for invoice in invoices:
        if not charged(invoice):
            continue
        billed.setdefault(month_start_of(invoice.period_start, zone), []).append(invoice)
    standing = {invoice.id for invoice in invoices if charged(invoice)}
    credited: dict[date, int] = {}
    for note in notes:
        if note.reversed_at is not None or note.invoice_id not in standing:
            continue
        month = month_start_of(note.created_at, zone)
        credited[month] = credited.get(month, 0) + note.tax_cents
    months = sorted(set(billed) | set(credited))
    return [
        TaxMonth(
            month_start=month,
            invoices=len(billed.get(month, [])),
            subtotal_cents=sum(invoice.subtotal_cents for invoice in billed.get(month, [])),
            tax_cents=sum(invoice.tax_cents for invoice in billed.get(month, [])),
            credited_tax_cents=credited.get(month, 0),
        )
        for month in months
    ]
