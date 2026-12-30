"""The pages that answer what a site is still owed and when it lands.

Kept apart from the held-money and portfolio pages because these read the due
dates rather than the cash on hand, and a reader chasing a late month does not
need the exposure table in front of them.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.carriers import Carrier
from bayline.domain.documents_layout import WIDTH, amount_rows, pair, stamp
from bayline.domain.facilities import Facility
from bayline.domain.finance import LateMonth
from bayline.domain.payments import Payment
from bayline.domain.reports_money_cash import MonthSlice
from bayline.domain.reports_money_due import (
    DueCarrier,
    DueMonth,
)
from bayline.domain.reports_money_refunds import RefundMonth
from bayline.money import format_usd


def render_receipt_position(
    *,
    receipt: Payment,
    carrier: Carrier,
    facility: Facility,
    applied: list[tuple[str, str, int]],
    refunds: list[tuple[datetime, int, str]],
    unallocated_cents: int,
) -> str:
    """Render one receipt's position: what it paid, what went back, what is left.

    A carrier on the phone about one cheque asks three questions in order, so the page answers
    them in that order. The rows come from the same readers `payment show` prints, so the page
    and the screen cannot quote different figures for the same cheque.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("RECEIPT POSITION")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("From", f"{carrier.name} ({carrier.code})"))
    lines.append(pair("Receipt", receipt.id))
    if receipt.reference:
        lines.append(pair("Reference", receipt.reference))
    lines.append(pair("Received", stamp(receipt.received_at, zone)))
    lines.extend(amount_rows("cheque", receipt.amount_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Settled", "Applied", left_width=52))
    lines.append("-" * WIDTH)
    for number, status, applied_cents in applied:
        lines.extend(amount_rows(f"{number} ({status})", applied_cents))
    if not applied:
        lines.append("nothing has been applied to an invoice yet")
    if refunds:
        lines.append("-" * WIDTH)
        lines.append(pair("Sent back", "Amount", left_width=52))
        lines.append("-" * WIDTH)
        for refunded_at, amount_cents, reason in refunds:
            lines.extend(amount_rows(f"{stamp(refunded_at, zone)[:10]} {reason}", amount_cents))
    lines.append("=" * WIDTH)
    lines.append(pair("Still held", format_usd(unallocated_cents), left_width=52))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_due_forecast(
    months: list[DueMonth], *, facility: Facility, as_of: datetime, within_days: int
) -> str:
    """Render the forward window as a month-by-month forecast page.

    A forecast is what a site shows the bank or the owner, so the page says the day it was made
    and how far ahead it looks: a month with no invoices is a month nothing is expected in, not
    a month the page forgot.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONEY FALLING DUE")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append(pair("Window", f"the next {within_days} days"))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Due", left_width=52))
    lines.append("-" * WIDTH)
    for month in months:
        lines.extend(
            amount_rows(
                f"{month.month_start.isoformat()[:7]} ({month.invoices} invoices)", month.due_cents
            )
        )
    lines.append("-" * WIDTH)
    lines.append(pair("Invoices", str(sum(month.invoices for month in months)), left_width=52))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Due in the window", format_usd(sum(month.due_cents for month in months)), left_width=52
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_late_months(
    months: list[LateMonth], *, facility: Facility, as_of: datetime, rate_text: str
) -> str:
    """Render the late money month by month as the page a collection meeting works from.

    The month is the month the bill fell due, so the oldest month on the page is the money that
    has been owed longest, and the charge is the rate the report was asked for rather than a
    second rule.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("LATE MONEY BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append(pair("Charge", f"{rate_text} a year"))
    lines.append("-" * WIDTH)
    lines.append(pair("Month due", "Overdue", left_width=52))
    lines.append("-" * WIDTH)
    for month in months:
        label = f"{month.month_start.isoformat()[:7]} ({month.invoices} invoices)"
        lines.extend(amount_rows(label, month.outstanding_cents))
        if month.charge_cents:
            lines.append(pair("  charge", format_usd(month.charge_cents), left_width=52))
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Overdue in all",
            format_usd(sum(month.outstanding_cents for month in months)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_refund_months(
    months: list[RefundMonth], *, facility: Facility, start: datetime, end: datetime
) -> str:
    """Render the money sent back month by month as the page a site files with its books.

    Each month prints what went back and how much of it came out of money on account, because
    the two are different questions: one reopens a bill, the other hands back a deposit nobody
    charged for.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("REFUNDS BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Sent back", left_width=52))
    lines.append("-" * WIDTH)
    for month in months:
        label = f"{month.month_start.isoformat()[:7]} ({month.refunds} refunds)"
        lines.extend(amount_rows(label, month.total_cents))
        if month.on_account_cents:
            lines.append(pair("  from account", format_usd(month.on_account_cents), left_width=52))
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Sent back in the period",
            format_usd(sum(month.total_cents for month in months)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_cash_months(
    months: list[MonthSlice], *, facility: Facility, start: datetime, end: datetime
) -> str:
    """Render a site's cash month by month, as the page a bookkeeper closes the month with.

    The net is receipts less refunds, the rule the weekly view and the period table follow, and
    the money still held is printed beside it because cash in hand is not the same as money the
    site may keep.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CASH BY MONTH")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append("-" * WIDTH)
    lines.append(pair("Month", "Net", left_width=52))
    lines.append("-" * WIDTH)
    for month in months:
        label = (
            f"{month.month_start.isoformat()[:7]} in {format_usd(month.receipts_cents)}, "
            f"out {format_usd(month.refunds_cents)}"
        )
        lines.extend(amount_rows(label, month.net_cents))
        if month.held_cents:
            lines.append(pair("  still held", format_usd(month.held_cents), left_width=52))
    lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Net in the period", format_usd(sum(month.net_cents for month in months)), left_width=52
        )
    )
    lines.append(
        pair(
            "Still held",
            format_usd(sum(month.held_cents for month in months)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_due_carriers(
    carriers: list[DueCarrier],
    *,
    facility: Facility,
    as_of: datetime,
    within_days: int,
    names: dict[str, str],
) -> str:
    """Render the due list rolled up per carrier as the calling sheet a site works from.

    One line per carrier with how many bills fall due, how soon the first one does and what
    they come to between them, the nearest date first, because that is the order the phone
    calls happen in.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("DUE BY CARRIER")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append(pair("Window", f"the next {within_days} days"))
    lines.append("-" * WIDTH)
    lines.append(pair("Carrier", "Due", left_width=52))
    lines.append("-" * WIDTH)
    for carrier in carriers:
        label = (
            f"{names.get(carrier.carrier_id, carrier.carrier_id)} "
            f"({carrier.invoices} invoices, first in {carrier.soonest_days_until}d)"
        )
        lines.extend(amount_rows(label, carrier.total_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Carriers", str(len(carriers)), left_width=52))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Due in the window",
            format_usd(sum(carrier.total_cents for carrier in carriers)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
