"""The position pages: what the site holds, and what the whole business is owed.

`payment unapplied --by-carrier --out` and `report portfolio --out` answer two questions an
owner asks in the same breath - whose money am I sitting on, and how does the business look
today - so their pages live together, beside the documents they are read next to.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.documents_layout import WIDTH, amount_rows, pair, stamp
from bayline.domain.facilities import Facility
from bayline.domain.held_money import HeldByCarrier, HeldMonth
from bayline.domain.portfolio import FacilityPosition
from bayline.domain.reports_exposure import (
    ExposureRow,
)
from bayline.domain.reports_money import (
    DriftRow,
)
from bayline.money import format_usd


def render_held_by_carrier(
    carriers: list[HeldByCarrier], *, facility: Facility, as_of: datetime
) -> str:
    """Render whose money a site is holding as the page the office pins up.

    One line per carrier: what it holds, how many receipts it took, and how long the
    oldest has been sitting there. The total is printed last because it is the number
    the site has to be able to pay back on demand.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONEY HELD ON ACCOUNT")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Carrier", "Held", left_width=52))
    lines.append("-" * WIDTH)
    for carrier in carriers:
        label = f"{carrier.name} ({carrier.receipt_count} receipts, oldest {carrier.oldest_days}d)"
        lines.extend(amount_rows(label, carrier.held_cents))
    lines.append("-" * WIDTH)
    held = sum(carrier.held_cents for carrier in carriers)
    lines.append(pair("Carriers", str(len(carriers)), left_width=52))
    lines.append("=" * WIDTH)
    lines.append(pair("Total held", format_usd(held), left_width=52))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_held_by_month(months: list[HeldMonth], *, facility: Facility, as_of: datetime) -> str:
    """Render the money a site holds, cut by the month it arrived, as the page it keeps.

    A month that still holds money is a month whose receipts nobody has matched to a bill
    yet, so the age of the oldest one is printed beside it: the page is read to decide what
    to chase, not only to total what is held.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONEY HELD ON ACCOUNT, BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Held", left_width=52))
    lines.append("-" * WIDTH)
    if not months:
        lines.append("no carrier is holding money here")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for month in months:
        label = (
            f"{month.month_start.isoformat()[:7]} "
            f"({month.receipt_count} receipts, oldest {month.oldest_days}d)"
        )
        lines.extend(amount_rows(label, month.held_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Months", str(len(months)), left_width=52))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Total held", format_usd(sum(month.held_cents for month in months)), left_width=52)
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_portfolio(rows: list[FacilityPosition], *, as_of: datetime, zone: str) -> str:
    """Render every site's position as the page the owner reads on a Monday.

    One line per site: what it is owed, how much of that is late, how old the oldest late
    bill is, what is in dispute and how many trailers are standing there. The totals at the
    foot are the whole business, which is the number nobody can get from one site's screen.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("PORTFOLIO")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Site", "Outstanding", left_width=44))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.facility.code} ({row.open_invoices} open, {row.overdue_cents // 100} late)"
        lines.extend(amount_rows(label, row.outstanding_cents))
        if row.disputes_open or row.trailers_on_site:
            lines.append(
                pair(
                    "  disputes / trailers",
                    f"{row.disputes_open} / {row.trailers_on_site}",
                    left_width=44,
                )
            )
    lines.append("-" * WIDTH)
    lines.append(pair("Sites", str(len(rows)), left_width=44))
    lines.append(
        pair(
            "Overdue",
            format_usd(sum(row.overdue_cents for row in rows)),
            left_width=44,
        )
    )
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Total outstanding",
            format_usd(sum(row.outstanding_cents for row in rows)),
            left_width=44,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_drift(rows: list[DriftRow], *, names: dict[str, str], as_of: datetime) -> str:
    """Render each carrier's statement against its invoices as the page to work from.

    A difference is the one figure on this page that has to be zero, so it is printed for
    every carrier and the page ends on whether the books agree at all. The office works
    down the list until the last line says they do.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("STATEMENT AGAINST INVOICES")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, "UTC")))
    lines.append("-" * WIDTH)
    lines.append(pair("Carrier", "Difference", left_width=52))
    lines.append("-" * WIDTH)
    for row in rows:
        lines.extend(amount_rows(names.get(row.carrier_id, row.carrier_id), row.difference_cents))
        if row.difference_cents:
            lines.append(
                pair(
                    "  statement / invoices",
                    f"{format_usd(row.statement_cents)} / {format_usd(row.invoices_cents)}",
                    left_width=52,
                )
            )
    lines.append("-" * WIDTH)
    lines.append(pair("Carriers", str(len(rows)), left_width=52))
    lines.append("=" * WIDTH)
    difference = sum(row.difference_cents for row in rows)
    lines.append(
        pair(
            "The books agree" if difference == 0 else "Difference to chase",
            format_usd(difference),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_exposure(
    rows: list[ExposureRow],
    *,
    facility: Facility,
    as_of: datetime,
    carrier_names: dict[str, str],
) -> str:
    """Render what detention is accruing on the trailers still standing on site.

    The page is a snapshot, so it says the moment it was taken: a carrier reading it tomorrow
    is reading yesterday's money. Each trailer prints the time it has stood and what it would
    be charged if it left at that moment, and the total at the foot is the site's exposure.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("DETENTION ACCRUING")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append(pair("Trailers", str(len(rows))))
    lines.append("-" * WIDTH)
    lines.append(pair("Trailer", "Accrued", left_width=48))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.trailer_number} {carrier_names.get(row.carrier_id, row.carrier_id)}"
        lines.extend(amount_rows(label, row.accrued_cents))
        lines.append(
            pair(
                "  arrived",
                f"{stamp(row.arrival_at, zone)} ({row.dwell_minutes} min, "
                f"{row.billable_minutes} billable)",
                left_width=48,
            )
        )
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Accruing in all",
            format_usd(sum(row.accrued_cents for row in rows)),
            left_width=48,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
