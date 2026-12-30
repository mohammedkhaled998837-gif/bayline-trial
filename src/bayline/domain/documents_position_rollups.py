"""Rollup pages: the position cut by month and by carrier.

Split out of :mod:`bayline.domain.documents_position` so the per-period and
per-carrier views of credits, aging and invoices keep their own module.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.credits import CreditCarrier, CreditMonth
from bayline.domain.documents_layout import WIDTH, amount_rows, pair, stamp
from bayline.domain.facilities import Facility
from bayline.domain.reports_money import (
    InvoiceCarrier,
    InvoiceMonth,
)
from bayline.domain.reports_money_aging import (
    AgingMonth,
)
from bayline.money import format_usd


def render_credit_months(months: list[CreditMonth], *, facility: Facility, title: str) -> str:
    """Render the credit notes month by month as the page a site files with its books.

    The tax part is printed beside the credit because a site claims it back, and a month's
    take-backs are printed beside its notes because a credit that was reversed cost the site
    nothing in the end and the two belong in front of whoever reads the page.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CREDIT NOTES BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Showing", title))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Credited", left_width=52))
    lines.append("-" * WIDTH)
    if not months:
        lines.append("no credit note was raised in this window")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for month in months:
        label = f"{month.month_start.isoformat()[:7]} ({month.notes} notes)"
        lines.extend(amount_rows(label, month.credited_cents))
        lines.append(pair("  tax", format_usd(month.tax_cents), left_width=52))
        if month.reversed_notes:
            lines.append(
                pair(
                    f"  taken back ({month.reversed_notes})",
                    format_usd(month.reversed_cents),
                    left_width=52,
                )
            )
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Credited in the window",
            format_usd(sum(month.credited_cents for month in months)),
            left_width=52,
        )
    )
    lines.append(
        pair(
            "Net of take-backs",
            format_usd(sum(month.net_cents for month in months)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_credit_carriers(carriers: list[CreditCarrier], *, facility: Facility, title: str) -> str:
    """Render the credit notes per carrier as the page a site reviews its goodwill from.

    A site that gives money back wants to know who keeps getting it, so the carriers are on
    the page in the order the report returns them, each with its notes, its tax part and what
    it was given back to it after the take-backs.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CREDIT NOTES BY CARRIER")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Showing", title))
    lines.append("-" * WIDTH)
    lines.append(pair("Carrier", "Credited", left_width=52))
    lines.append("-" * WIDTH)
    if not carriers:
        lines.append("no credit note was raised in this window")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for carrier in carriers:
        label = f"{carrier.name} ({carrier.notes} notes)"
        lines.extend(amount_rows(label, carrier.credited_cents))
        lines.append(pair("  tax", format_usd(carrier.tax_cents), left_width=52))
        if carrier.reversed_notes:
            lines.append(
                pair(
                    f"  taken back ({carrier.reversed_notes})",
                    format_usd(carrier.reversed_cents),
                    left_width=52,
                )
            )
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Credited in the window",
            format_usd(sum(carrier.credited_cents for carrier in carriers)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_aging_months(months: list[AgingMonth], *, facility: Facility, as_of: datetime) -> str:
    """Render the age bands at each month end as the page a site reads its collections from.

    A flat total with a growing oldest band is a site whose carriers are paying more slowly,
    which the single-day report cannot show; so the four bands are printed side by side for
    every month end and the oldest is called out at the foot.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("AGING, MONTH BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)[:10]))
    lines.append("-" * WIDTH)
    lines.append(pair("Month end", "Outstanding", left_width=44))
    lines.append("-" * WIDTH)
    if not months:
        lines.append("nothing was outstanding at any month end in the window")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for month in months:
        label = f"{month.month_end.isoformat()} {format_usd(month.bands[0])} under 30 days"
        lines.extend(amount_rows(label, month.total_cents))
        lines.append(
            pair(
                "  " + " / ".join(format_usd(band) for band in month.bands[1:]),
                format_usd(month.oldest_cents),
                left_width=44,
            )
        )
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Oldest band at the last close",
            format_usd(months[-1].oldest_cents),
            left_width=44,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_invoice_months(
    months: list[InvoiceMonth], *, facility: Facility, as_of: datetime
) -> str:
    """Render what a site billed month by month, and what of it is still owed.

    A month whose bills were all settled reads as billed money with nothing left on it, so the
    page answers "are we billing steadily, and is the money coming in" in one look instead of
    two reports read side by side.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("BILLED, MONTH BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)[:10]))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Billed", left_width=48))
    lines.append("-" * WIDTH)
    if not months:
        lines.append("nothing was billed in the window")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for month in months:
        label = f"{month.month_start.isoformat()[:7]} ({month.invoice_count} invoices)"
        lines.extend(amount_rows(label, month.billed_cents))
        lines.append(pair("  still owed", format_usd(month.outstanding_cents), left_width=48))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoices", str(sum(month.invoice_count for month in months)), left_width=48))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Billed in the window",
            format_usd(sum(month.billed_cents for month in months)),
            left_width=48,
        )
    )
    lines.append(
        pair(
            "Still owed",
            format_usd(sum(month.outstanding_cents for month in months)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_invoice_carriers(
    carriers: list[InvoiceCarrier], *, facility: Facility, as_of: datetime
) -> str:
    """Render what each carrier was billed at a site, and what it still owes.

    The order is the one the report returns - the account that owes the most first - because
    the page is read to decide who to call, not to read alphabetically. The foot is what the
    site is owed altogether, which is the figure the aging report calls its total.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("BILLED PER CARRIER")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)[:10]))
    lines.append("-" * WIDTH)
    lines.append(pair("Carrier", "Still owed", left_width=52))
    lines.append("-" * WIDTH)
    if not carriers:
        lines.append("nothing has been billed here")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for carrier in carriers:
        label = (
            f"{carrier.name} ({carrier.invoice_count} bills, "
            f"{format_usd(carrier.billed_cents)} billed)"
        )
        lines.extend(amount_rows(label, carrier.outstanding_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Carriers", str(len(carriers)), left_width=52))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Billed in all",
            format_usd(sum(carrier.billed_cents for carrier in carriers)),
            left_width=52,
        )
    )
    lines.append(
        pair(
            "Still owed",
            format_usd(sum(carrier.outstanding_cents for carrier in carriers)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
