"""Ledger pages: what is due, late, aging, refunded and reconciled.

Split out of :mod:`bayline.domain.documents` so each page family keeps its own
module; the fixed-width helpers live in :mod:`bayline.domain.documents_layout`.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.documents_layout import WIDTH, amount_rows, pair, stamp
from bayline.domain.facilities import Facility
from bayline.domain.finance import LateCharge
from bayline.domain.refunds import Refund
from bayline.domain.reports_money import (
    CarrierReconciliation,
)
from bayline.domain.reports_money_aging import (
    AgingBucket,
)
from bayline.domain.reports_money_due import (
    DueRow,
)
from bayline.domain.reports_money_refunds import (
    RefundSummary,
)
from bayline.domain.worklist import CHASE, DISPUTE, OVER_LIMIT, PROMISE_PAST_ITS_DAY, WorkItem
from bayline.money import format_usd


def render_due(rows: list[DueRow], *, facility: Facility, as_of: datetime, within_days: int) -> str:
    """Render what falls due in the next few days as a page the office works from.

    The page is a calling sheet, not a bill: one line per invoice with the day it is
    due and what is still owed, so whoever rings the carrier reads a date and a
    number instead of opening every invoice in turn.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("DUE SHORTLY")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append(pair("Window", f"the next {within_days} days"))
    lines.append("=" * WIDTH)
    lines.append(pair("Invoice", "Due", left_width=46))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.number} ({row.days_until}d)"
        lines.append(pair(label, stamp(row.due_at, zone)[:10], left_width=46))
        lines.extend(amount_rows("  still owed", row.outstanding_cents))
    lines.append("=" * WIDTH)
    lines.append(pair("Invoices", str(len(rows))))
    lines.append(pair("Due in the window", format_usd(sum(row.outstanding_cents for row in rows))))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_late(
    rows: list[LateCharge],
    *,
    facility: Facility,
    as_of: datetime,
    grace_days: int,
    rate_text: str,
) -> str:
    """Render what is late as a page, with the rate and the grace it was measured at.

    A page that shows a charge has to show the terms it was worked out under, or the
    carrier cannot check the arithmetic and the office cannot defend it.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("LATE PAYMENT")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone), left_width=56))
    lines.append(pair("Grace", f"{grace_days} days", left_width=56))
    lines.append(pair("Rate", f"{rate_text} a year", left_width=56))
    lines.append("=" * WIDTH)
    lines.append(pair("Carrier", "Overdue", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.carrier_id} ({len(row.invoices)} late, {row.days_late}d at worst)"
        lines.extend(amount_rows(label, row.outstanding_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoice", "Charge", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        for invoice in row.invoices:
            label = f"{invoice.number} {invoice.days_late}d late"
            lines.extend(amount_rows(label, invoice.charge_cents))
    lines.append("=" * WIDTH)
    overdue = format_usd(sum(row.outstanding_cents for row in rows))
    lines.append(pair("Overdue in total", overdue, left_width=56))
    lines.append(
        pair("Charge in total", format_usd(sum(row.charge_cents for row in rows)), left_width=56)
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_aging(rows: list[AgingBucket], *, facility: Facility, as_of: datetime) -> str:
    """Render the aging report as a page a site keeps for its collection call.

    The buckets are the same ones the table shows, and the foot is what the site is
    owed altogether, so the sheet and the screen cannot disagree about the day.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("OUTSTANDING BY AGE")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone), left_width=56))
    lines.append("=" * WIDTH)
    lines.append(pair("Bucket", "Outstanding", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.label} ({row.invoice_count} invoice(s))"
        if row.promised_cents:
            label += f", promised {format_usd(row.promised_cents)}"
        lines.extend(amount_rows(label, row.total_cents))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Owed in total", format_usd(sum(row.total_cents for row in rows)), left_width=56)
    )
    promised = sum(row.promised_cents for row in rows)
    if promised:
        # The table beside the page names the promised money per band; the page says it in
        # the band's own line, because a collection call reads one page and not two.
        lines.append(pair("Of which promised", format_usd(promised), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_refunds(
    rows: list[RefundSummary],
    refunds: list[Refund],
    *,
    facility: Facility,
    start: datetime,
    end: datetime,
) -> str:
    """Render a period's refunds as a page: the totals per carrier, then each one.

    A carrier that asks "what did you send back and why" gets both answers on one
    page: the totals it can check against its bank, and the reason for each movement.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("REFUNDS")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append("=" * WIDTH)
    lines.append(pair("Carrier", "Refunded", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.carrier_id} ({row.refunds} refund(s))"
        lines.extend(amount_rows(label, row.total_cents))
    lines.append("=" * WIDTH)
    total = format_usd(sum(row.total_cents for row in rows))
    lines.append(pair("Refunded in the period", total, left_width=56))
    lines.append(
        pair(
            "Of which money on account",
            format_usd(sum(r.on_account_cents for r in rows)),
            left_width=56,
        )
    )
    if refunds:
        lines.append("-" * WIDTH)
        lines.append(pair("Date, carrier and reason", "Amount", left_width=56))
        lines.append("-" * WIDTH)
        for refund in refunds:
            label = f"{stamp(refund.refunded_at, zone)[:10]} {refund.carrier_id} {refund.reason}"
            lines.extend(amount_rows(label, refund.amount_cents))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_reconciliation(
    rows: list[CarrierReconciliation],
    *,
    facility: Facility,
    start: datetime,
    end: datetime,
) -> str:
    """Render a period's cash per carrier as a page the site keeps.

    A month-end file: what each carrier paid, what went back, the net a bank
    statement is checked against, and the part of it still waiting for an invoice.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("RECONCILIATION")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append("=" * WIDTH)
    lines.append(pair("Carrier", "Net", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{row.carrier_id} ({row.receipts_cents} in, {row.refunds_cents} out)"
        lines.extend(amount_rows(label, row.net_cents))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Net for the period", format_usd(sum(row.net_cents for row in rows)), left_width=56)
    )
    lines.append(
        pair(
            "Still held on account",
            format_usd(sum(row.held_cents for row in rows)),
            left_width=56,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_worklist(
    rows: list[WorkItem],
    *,
    facility: Facility,
    as_of: datetime,
    titles: dict[str, str],
) -> str:
    """Render the morning list as a page, one block per kind of call.

    The page is what a supervisor reads over a shoulder, so the kinds are grouped rather than
    mixed: a promise the carrier did not keep, the disputes blocking a bill, and the bills
    that are simply late. The foot is the money on the list, which is the figure the morning
    is about.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("TODAY'S CALLS")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone), left_width=56))
    lines.append("=" * WIDTH)
    for kind in (PROMISE_PAST_ITS_DAY, DISPUTE, OVER_LIMIT, CHASE):
        group = [row for row in rows if row.kind == kind]
        if not group:
            continue
        lines.append(pair(titles[kind], str(len(group)), left_width=56))
        lines.append("-" * WIDTH)
        for row in group:
            label = f"  {row.subject} ({row.days}d, {row.note})"
            lines.extend(amount_rows(label, row.amount_cents))
        lines.append("-" * WIDTH)
    lines.append("=" * WIDTH)
    lines.append(
        pair("On the list", format_usd(sum(row.amount_cents for row in rows)), left_width=56)
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
