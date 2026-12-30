"""The invoice as a document the operator can send.

A carrier's accounts payable wants a page, not a JSON payload: who billed whom,
for which period, what the lines were, and what is still owed after the credit
notes and the receipts. The layout is fixed width so it survives a plain-text
email and a monospaced attachment alike.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.carrier_scorecards import CarrierScorecard
from bayline.domain.carriers import Carrier
from bayline.domain.credits import CreditNote
from bayline.domain.documents_layout import (
    WIDTH,
    _describe,
    _period,
    amount_rows,
    pair,
    stamp,
)
from bayline.domain.facilities import Facility
from bayline.domain.invoice_history import HistoryEntry
from bayline.domain.invoicing import Invoice, outstanding_cents
from bayline.domain.payments import Payment
from bayline.domain.receipt_history import ReceiptEntry
from bayline.domain.remittance import Remittance
from bayline.domain.reports_money import (
    HeldRow,
    WeekSlice,
)
from bayline.domain.statements import (
    Statement,
)
from bayline.money import format_usd


def render_invoice(
    invoice: Invoice,
    *,
    facility: Facility,
    carrier: Carrier,
    credit_notes: list[CreditNote],
    payments: list[Payment],
) -> str:
    """Render one invoice, its credit notes and its receipts as a plain-text page."""

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append(f"INVOICE {invoice.number}")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Billed to", f"{carrier.name} ({carrier.code})"))
    if carrier.contact_email:
        lines.append(pair("Contact", carrier.contact_email))
    lines.append(pair("Period", _period(invoice, zone)))
    lines.append(pair("Status", invoice.status))
    if invoice.issued_at is not None:
        lines.append(pair("Issued", stamp(invoice.issued_at, zone)))
    if invoice.due_at is not None:
        lines.append(pair("Due", stamp(invoice.due_at, zone)))
    lines.append("-" * WIDTH)
    lines.append(pair("Description", "Amount", left_width=56))
    lines.append("-" * WIDTH)
    for line in invoice.lines:
        lines.extend(
            amount_rows(_describe(line.description, line.quantity_minutes), line.amount_cents)
        )
    lines.append("-" * WIDTH)
    lines.append(pair("Subtotal", format_usd(invoice.subtotal_cents), left_width=56))
    if invoice.tax_cents:
        lines.append(pair("Tax", format_usd(invoice.tax_cents), left_width=56))
    lines.append(pair("Total", format_usd(invoice.total_cents), left_width=56))

    credited = sum(note.amount_cents for note in credit_notes)
    received = sum(receipt.amount_cents for receipt in payments)
    if credit_notes:
        lines.append("-" * WIDTH)
        for note in credit_notes:
            lines.extend(amount_rows(f"Credit {note.number}: {note.reason}", -note.amount_cents))
            if note.tax_cents:
                lines.append(
                    f"    net {format_usd(note.net_cents)}, tax {format_usd(note.tax_cents)}"
                )
        lines.append(pair("Credited", format_usd(-credited), left_width=56))
    if payments:
        lines.append("-" * WIDTH)
        for receipt in payments:
            reference = receipt.reference or receipt.id
            lines.extend(
                amount_rows(
                    f"Received {stamp(receipt.received_at, zone)} ({reference})",
                    -receipt.amount_cents,
                )
            )
        lines.append(pair("Received", format_usd(-received), left_width=56))
    lines.append("=" * WIDTH)
    outstanding = outstanding_cents(invoice, credited_cents=credited, paid_cents=received)
    lines.append(pair("Balance due", format_usd(outstanding), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_statement(
    statement: Statement,
    *,
    carrier: Carrier,
    zone: str,
    start: datetime,
    end: datetime,
) -> str:
    """Render one carrier's account over a period as a page to send.

    A carrier can be billed at several sites, so the page names the carrier and
    the period rather than one facility.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append(f"STATEMENT {carrier.code}")
    lines.append("=" * WIDTH)
    lines.append(pair("To", f"{carrier.name} ({carrier.code})"))
    if carrier.contact_email:
        lines.append(pair("Contact", carrier.contact_email))
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append(
        pair("Opening balance", format_usd(statement.opening_balance_cents), left_width=56)
    )
    lines.append("-" * WIDTH)
    lines.append(pair("Date and reference", "Amount", left_width=56))
    lines.append("-" * WIDTH)
    for row in statement.lines:
        label = f"{stamp(row.occurred_at, zone)[:10]} {row.kind} {row.reference}"
        lines.extend(amount_rows(label, row.amount_cents))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Closing balance", format_usd(statement.closing_balance_cents), left_width=56)
    )
    if statement.memos:
        lines.append("-" * WIDTH)
        lines.append(pair("Received, not against an invoice", "Amount", left_width=56))
        lines.append("-" * WIDTH)
        for memo in statement.memos:
            label = f"{stamp(memo.occurred_at, zone)[:10]} {memo.reference}"
            lines.extend(amount_rows(label, memo.amount_cents))
    room = statement.credit_room_cents
    if room is not None:
        # The ceiling the account was given, read against the balance the statement closes
        # on: a carrier that is past it should not have to find that on another page.
        lines.append("-" * WIDTH)
        lines.append(pair("Credit limit", format_usd(statement.limit_cents), left_width=56))
        if room < 0:
            lines.append(pair("Past the limit by", format_usd(-room), left_width=56))
        else:
            lines.append(pair("Room left", format_usd(room), left_width=56))
    if statement.on_account_cents:
        # The carrier paid this and no invoice used it, so it is not in the balance;
        # a statement that hides it invites the same question every month.
        lines.append(
            pair(
                "Money on account (not in the balance)",
                format_usd(statement.on_account_cents),
                left_width=56,
            )
        )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_weeks(
    rows: list[WeekSlice], *, facility: Facility, start: datetime, end: datetime
) -> str:
    """Render a site's cash week by week as a page the office keeps.

    The page is the period at a glance: the week that took the money, the week that
    sent it back, and what is still held from each of them.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CASH BY WEEK")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append("=" * WIDTH)
    lines.append(pair("Week of", "Net", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = (
            f"{row.week_start.isoformat()} "
            f"(in {format_usd(row.receipts_cents)}, out {format_usd(row.refunds_cents)})"
        )
        lines.extend(amount_rows(label, row.net_cents))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Net for the period", format_usd(sum(row.net_cents for row in rows)), left_width=56)
    )
    lines.append(
        pair(
            "Still held from these weeks",
            format_usd(sum(row.held_cents for row in rows)),
            left_width=56,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_held(rows: list[HeldRow], *, facility: Facility, as_of: datetime) -> str:
    """Render money sitting on account as the queue the office works through.

    Each line is a receipt with its reference and its age, oldest first, because the
    question is which cheque to apply today. The page says what is stale rather than
    leaving the reader to compare dates against a rule they have to remember.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONEY HELD ON ACCOUNT")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append("=" * WIDTH)
    lines.append(pair("Receipt", "Held", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = f"{stamp(row.received_at, zone)[:10]} {row.reference} ({row.age_days}d)"
        lines.extend(amount_rows(label, row.held_cents))
    lines.append("=" * WIDTH)
    lines.append(
        pair("Held in all", format_usd(sum(row.held_cents for row in rows)), left_width=56)
    )
    lines.append(
        pair("Older than a month", str(sum(1 for row in rows if row.stale)), left_width=56)
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_scorecard(
    rows: list[CarrierScorecard],
    *,
    facility: Facility,
    start: datetime,
    end: datetime,
    grace_minutes: int,
) -> str:
    """Render how each carrier used the windows it booked, as a page to send.

    A carrier arguing about a no-show is answered with its own row and the grace the
    site measures lateness by, so the numbers on the page are the numbers the office
    worked from rather than a different cut of the same bookings.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("CARRIER SCORECARD")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append(pair("Period", f"{stamp(start, zone)[:10]} to {stamp(end, zone)[:10]}"))
    lines.append(pair("On time within", f"{grace_minutes} minutes of the booked start"))
    lines.append("=" * WIDTH)
    lines.append(pair("Carrier", "Kept / booked", left_width=56))
    lines.append("-" * WIDTH)
    for row in rows:
        label = (
            f"{row.carrier_id} ({row.completed} of {row.booked}, "
            f"{row.cancelled} cancelled, {row.no_shows} no-show)"
        )
        lines.append(pair(label, f"{row.completion_basis_points / 100:.1f}%", left_width=56))
    lines.append("-" * WIDTH)
    lines.append(pair("Late arrivals", str(sum(row.late_arrivals for row in rows)), left_width=56))
    lines.append(
        pair("Minutes late in all", str(sum(row.lateness_minutes for row in rows)), left_width=56)
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_remittance(remittance: Remittance, *, facility: Facility, carrier: Carrier) -> str:
    """Render one payment as the advice a carrier files against its cheque.

    The page answers three questions in order: what arrived, which invoices it paid
    and by how much, and what of it nothing used. The last line is the one accounts
    payable queries, so it is printed even when it is zero.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("REMITTANCE ADVICE")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("From", f"{carrier.name} ({carrier.code})"))
    lines.append(pair("Reference", remittance.reference))
    lines.append(pair("Received", stamp(remittance.received_at, zone)))
    lines.append(pair("Amount", format_usd(remittance.amount_cents)))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoice", "Applied", left_width=56))
    lines.append("-" * WIDTH)
    for line in remittance.lines:
        label = f"{line.number} of {format_usd(line.invoice_total_cents)}"
        lines.extend(amount_rows(label, line.applied_cents))
        if line.still_owed_cents:
            lines.append(pair("  still owed", format_usd(line.still_owed_cents), left_width=56))
    lines.append("-" * WIDTH)
    lines.append(pair("Applied to invoices", format_usd(remittance.applied_cents), left_width=56))
    lines.append(pair("Held on account", format_usd(remittance.unapplied_cents), left_width=56))
    lines.append("=" * WIDTH)
    lines.append(pair("Total", format_usd(remittance.amount_cents), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_carrier_remittance(
    advices: list[Remittance],
    *,
    facility: Facility,
    carrier: Carrier,
    window: str,
) -> str:
    """Render every cheque one carrier sent in a window as one page.

    A carrier's accounts payable asks one question a month: what did we pay you, and
    what did each cheque settle. The page answers it in that order - the window, then a
    block per cheque with its invoices, then the totals - and each block is the same
    advice ``render_remittance`` prints, so the month and the single cheque agree.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("REMITTANCE SUMMARY")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("From", f"{carrier.name} ({carrier.code})"))
    lines.append(pair("Window", window))
    lines.append(pair("Receipts", str(len(advices))))
    if not advices:
        lines.append("-" * WIDTH)
        lines.append("no money arrived from this carrier in this window")
        lines.append("=" * WIDTH)
        return "\n".join(lines) + "\n"
    for advice in advices:
        lines.append("-" * WIDTH)
        lines.append(pair("Received", stamp(advice.received_at, zone)))
        lines.append(pair("Reference", advice.reference))
        lines.extend(amount_rows("cheque", advice.amount_cents))
        for line in advice.lines:
            label = f"settled {line.number} of {format_usd(line.invoice_total_cents)}"
            lines.extend(amount_rows(label, line.applied_cents))
        if advice.unapplied_cents:
            lines.append(
                pair("  held on account", format_usd(advice.unapplied_cents), left_width=56)
            )
    lines.append("=" * WIDTH)
    total = sum(advice.amount_cents for advice in advices)
    applied = sum(advice.applied_cents for advice in advices)
    held = sum(advice.unapplied_cents for advice in advices)
    lines.append(pair("Applied to invoices", format_usd(applied), left_width=56))
    lines.append(pair("Held on account", format_usd(held), left_width=56))
    lines.append(pair("Total received", format_usd(total), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_receipt(
    entries: list[ReceiptEntry],
    *,
    receipt: Payment,
    facility: Facility,
    carrier: Carrier,
) -> str:
    """Render one receipt's trail as a page a carrier can be sent.

    It answers the narrow question a carrier asks about a single cheque: what arrived,
    what it paid, what went back, and what is still held.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append(f"RECEIPT {receipt.id}")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("From", f"{carrier.name} ({carrier.code})"))
    if receipt.reference:
        lines.append(pair("Reference", receipt.reference))
    lines.append(pair("Received", format_usd(receipt.amount_cents), left_width=56))
    lines.append("-" * WIDTH)
    lines.append(pair("Date and movement", "Amount", left_width=56))
    lines.append("-" * WIDTH)
    for entry in entries:
        label = f"{stamp(entry.occurred_at, zone)[:10]} {entry.kind} {entry.reference}"
        lines.extend(amount_rows(label, entry.amount_cents))
        lines.append(pair("  held", format_usd(entry.held_cents), left_width=56))
    lines.append("=" * WIDTH)
    held = entries[-1].held_cents if entries else receipt.amount_cents
    lines.append(pair("Still held", format_usd(held), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def render_history(
    entries: list[HistoryEntry],
    *,
    invoice: Invoice,
    facility: Facility,
    carrier: Carrier,
) -> str:
    """Render one invoice's money trail as a page a carrier can be sent.

    A carrier asking "why is this one still open" gets the answer in the order it
    happened, with the balance after each line, so nothing has to be explained in
    the covering email.
    """

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append(f"ACCOUNT HISTORY {invoice.number}")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("To", f"{carrier.name} ({carrier.code})"))
    lines.append(pair("Invoice total", format_usd(invoice.total_cents)))
    lines.append("-" * WIDTH)
    lines.append(pair("Date and movement", "Amount", left_width=56))
    lines.append("-" * WIDTH)
    for entry in entries:
        label = f"{stamp(entry.occurred_at, zone)[:10]} {entry.kind} {entry.reference}"
        lines.extend(amount_rows(label, entry.amount_cents))
        lines.append(pair("  balance", format_usd(entry.balance_cents), left_width=56))
    lines.append("=" * WIDTH)
    closing = entries[-1].balance_cents if entries else invoice.total_cents
    lines.append(pair("Still owed", format_usd(closing), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
