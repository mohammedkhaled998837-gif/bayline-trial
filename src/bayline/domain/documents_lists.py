"""The list pages: a filtered set of invoices as the sheet an operator works down.

`invoice list` prints a table on a screen. The same rows printed on paper are a worklist: the
office marks off what it has chased, and the totals at the foot are what the filter comes to.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.days import day_text
from bayline.domain.disputes import CarrierDisputes, DisputeMonth
from bayline.domain.documents_layout import WIDTH, amount_rows, pair
from bayline.domain.facilities import Facility
from bayline.domain.invoicing import Invoice
from bayline.money import format_usd


@dataclass(frozen=True, slots=True)
class InvoiceListLine:
    """One invoice on a list, with the figures the sheet prints.

    Built once by the command and used by the table, the JSON and the page, so the three
    cannot show a different balance for the same invoice.
    """

    number: str
    period_start: datetime
    period_end: datetime
    status: str
    total_cents: int
    outstanding_cents: int
    lines: int

    def period(self, zone: str) -> str:
        """The billing period as one short string, read in the site's own calendar.

        A March period is stored as the last evening of February in UTC, so the stored date
        is a day early for any site east of it; the sheet a carrier reads says the day the
        site was on.
        """

        return f"{day_text(self.period_start, zone)} to {day_text(self.period_end, zone)}"


def render_invoice_list(
    rows: list[InvoiceListLine],
    *,
    facility: Facility,
    title: str,
    zone: str,
    as_of: datetime | None = None,
) -> str:
    """Render a filtered list of invoices as the sheet the office works down.

    The title says what the filter was - a carrier, a status, a due window - because a sheet
    with no heading is a sheet nobody can check against the screen it came from. The totals at
    the foot are what the listed invoices were billed and what they still owe.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("INVOICES")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Showing", title))
    if as_of is not None:
        lines.append(pair("Printed", day_text(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoice", "Balance", left_width=48))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.number} {row.status} {row.period(zone)}"
        lines.extend(amount_rows(label, row.outstanding_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoices", str(len(rows)), left_width=48))
    lines.append(
        pair(
            "Billed",
            format_usd(sum(row.total_cents for row in rows)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Still owed",
            format_usd(sum(row.outstanding_cents for row in rows)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def invoice_list_line(invoice: Invoice, *, outstanding_cents: int) -> InvoiceListLine:
    """One invoice as a list row, from the invoice and the balance already worked out."""

    return InvoiceListLine(
        number=invoice.number,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        status=invoice.status,
        total_cents=invoice.total_cents,
        outstanding_cents=outstanding_cents,
        lines=len(invoice.lines),
    )


def render_findings(groups: list[tuple[str, list[tuple[str, str]]]]) -> str:
    """Render the money check's findings as the sheet the office works down.

    The findings arrive already grouped by rule, in the order the checks run, because the
    first rule is usually the cause of the ones under it. The count at the top is what tells an
    operator whether this is one bad row or a bad import.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONEY CHECK")
    lines.append("=" * WIDTH)
    if not groups:
        lines.append("every invoice, receipt and allocation agrees with the rules")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    lines.append(pair("Findings", str(sum(len(rows) for _, rows in groups))))
    lines.append(pair("Rules broken", str(len(groups))))
    for code, rows in groups:
        lines.append("-" * WIDTH)
        lines.append(pair(code, f"{len(rows)} finding(s)", left_width=52))
        for subject, detail in rows:
            lines.append(f"  {subject}")
            lines.append(f"    {detail}")
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


@dataclass(frozen=True, slots=True)
class CreditNoteLine:
    """One credit note on the sheet: what it took off which bill, and whether it was taken back."""

    number: str
    raised_on: str
    amount_cents: int
    tax_cents: int
    reason: str
    invoice_number: str
    reversed_on: str | None


def render_credit_notes(notes: list[CreditNoteLine], *, facility: Facility, title: str) -> str:
    """Render the credit notes as the sheet a site files with the bills they reduced.

    The tax part is printed beside the amount because a site claims it back, and a note that
    was taken back says so on its own line rather than disappearing: the document may already
    be with the carrier.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CREDIT NOTES")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Showing", title))
    lines.append("-" * WIDTH)
    lines.append(pair("Note", "Credited", left_width=48))
    lines.append("-" * WIDTH)
    for note in notes:
        label = f"{note.number} {note.invoice_number} {note.raised_on} {note.reason}"
        lines.extend(amount_rows(label, note.amount_cents))
        lines.append(pair("  tax", format_usd(note.tax_cents), left_width=48))
        if note.reversed_on is not None:
            lines.append(pair("  taken back", note.reversed_on, left_width=48))
    lines.append("-" * WIDTH)
    lines.append(pair("Notes", str(len(notes)), left_width=48))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Credited in all", format_usd(sum(note.amount_cents for note in notes)), left_width=48)
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


@dataclass(frozen=True, slots=True)
class DisputeLine:
    """One open objection on the sheet: what is contested, by whom, and for how long."""

    invoice_number: str
    carrier_name: str
    opened_on: str
    days_open: int
    contested_cents: int
    reason: str


def render_open_disputes(
    disputes: list[DisputeLine], *, heading: str, title: str, as_of: datetime, zone: str
) -> str:
    """Render the open objections as the sheet an office works down with the carriers.

    The age is printed beside every line because an objection nobody answers is the
    one that turns into a chargeback, and the total is what the site still has at
    stake while they are open. The heading says what the list was narrowed to, so a
    carrier's copy can be checked against the screen it came from.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("OPEN DISPUTES")
    lines.append(heading)
    lines.append("=" * WIDTH)
    lines.append(pair("Showing", title))
    lines.append(pair("Printed", day_text(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoice", "Contested", left_width=48))
    lines.append("-" * WIDTH)
    if not disputes:
        lines.append("nothing is being contested")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for dispute in disputes:
        label = (
            f"{dispute.invoice_number} {dispute.carrier_name} "
            f"{dispute.opened_on} open {dispute.days_open}d"
        )
        lines.extend(amount_rows(label, dispute.contested_cents))
        lines.append(f"  {dispute.reason}")
    lines.append("-" * WIDTH)
    lines.append(pair("Open", str(len(disputes)), left_width=48))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Contested in all",
            format_usd(sum(dispute.contested_cents for dispute in disputes)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_invoice_credits(
    notes: list[CreditNoteLine],
    *,
    invoice: Invoice,
    carrier_name: str,
    facility: Facility,
    owed_cents: int,
    zone: str,
) -> str:
    """Render the credits against one invoice as the page a site sends with a query.

    A carrier that asks why a bill dropped gets this: what was credited, when, why, and what
    the invoice owes after it. The owed figure is passed in from the one place that answers a
    balance, so the page and the invoice screen cannot disagree about what is left.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CREDITS AGAINST ONE INVOICE")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Invoice", invoice.number))
    lines.append(pair("Carrier", carrier_name))
    lines.append(pair("Billed", format_usd(invoice.total_cents)))
    lines.append("-" * WIDTH)
    lines.append(pair("Note", "Credited", left_width=48))
    lines.append("-" * WIDTH)
    if not notes:
        lines.append("nothing has been credited against this invoice")
        lines.append("=" * WIDTH)
        lines.append(pair("Still owed", format_usd(owed_cents), left_width=48))
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for note in notes:
        label = f"{note.number} {note.raised_on} {note.reason}"
        lines.extend(amount_rows(label, note.amount_cents))
        lines.append(pair("  tax", format_usd(note.tax_cents), left_width=48))
        if note.reversed_on is not None:
            lines.append(pair("  taken back", note.reversed_on, left_width=48))
    lines.append("-" * WIDTH)
    lines.append(pair("Notes", str(len(notes)), left_width=48))
    lines.append("=" * WIDTH)
    lines.append(pair("Still owed", format_usd(owed_cents), left_width=48))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_disputes_by_carrier(
    carriers: list[CarrierDisputes], *, heading: str, as_of: datetime, zone: str
) -> str:
    """Render the open objections per carrier as the page a site reviews its exposure from.

    The page answers "who is contesting us, and how much is at stake" without reading every
    objection: the count, the money contested and the age of the oldest one, the account with
    the most money at stake first, because that is the call to make today.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("OPEN DISPUTES BY CARRIER")
    lines.append(heading)
    lines.append("=" * WIDTH)
    lines.append(pair("Printed", day_text(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Carrier", "Contested", left_width=48))
    lines.append("-" * WIDTH)
    if not carriers:
        lines.append("nothing is being contested")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for carrier in carriers:
        label = f"{carrier.name} ({carrier.open_count} open, oldest {carrier.oldest_days}d)"
        lines.extend(amount_rows(label, carrier.contested_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Carriers", str(len(carriers)), left_width=48))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Contested in all",
            format_usd(sum(carrier.contested_cents for carrier in carriers)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


@dataclass(frozen=True, slots=True)
class DisputeHistoryLine:
    """One objection on an invoice's page, whatever became of it."""

    opened_on: str
    status: str
    reason: str
    credit_cents: int | None
    note: str | None


def render_invoice_disputes(
    disputes: list[DisputeHistoryLine],
    *,
    invoice_number: str,
    carrier_name: str,
    facility: Facility,
    zone: str,
) -> str:
    """Render every objection on one invoice as the page a site attaches to a reply.

    A carrier that contested a charge twice wants the whole exchange, not only what is still
    open, so a resolved objection stays on the page with what was decided and why. That is also
    what stops a site answering the same objection twice.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("OBJECTIONS TO ONE INVOICE")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Invoice", invoice_number))
    lines.append(pair("Carrier", carrier_name))
    lines.append("-" * WIDTH)
    if not disputes:
        lines.append("nothing has been contested on this invoice")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for dispute in disputes:
        lines.append(pair(f"{dispute.opened_on} {dispute.status}", dispute.reason))
        if dispute.credit_cents is not None:
            lines.append(pair("  credited", format_usd(dispute.credit_cents)))
        if dispute.note is not None:
            lines.append(f"  {dispute.note}")
        lines.append("-" * WIDTH)
    lines.append(pair("Objections", str(len(disputes))))
    lines.append(
        pair(
            "Credited in all",
            format_usd(sum(dispute.credit_cents or 0 for dispute in disputes)),
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_disputes_by_month(
    months: list[DisputeMonth], *, heading: str, as_of: datetime, zone: str
) -> str:
    """Render the open objections by the month they were raised in.

    A month that still has objections open is a month the office has not finished with, so the
    age of the oldest one is printed beside it and the oldest month comes first.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("OPEN DISPUTES BY MONTH RAISED")
    lines.append(heading)
    lines.append("=" * WIDTH)
    lines.append(pair("Printed", day_text(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Contested", left_width=48))
    lines.append("-" * WIDTH)
    if not months:
        lines.append("nothing is being contested")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for month in months:
        label = (
            f"{month.month_start.isoformat()[:7]} "
            f"({month.open_count} open, oldest {month.oldest_days}d)"
        )
        lines.extend(amount_rows(label, month.contested_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Months", str(len(months)), left_width=48))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Contested in all",
            format_usd(sum(month.contested_cents for month in months)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
