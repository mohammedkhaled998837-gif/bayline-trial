"""The pages that go out on a schedule: a reminder and the weekly digest.

An invoice page and a statement belong to one account; these two belong to a
date. They are kept apart from ``domain.documents`` for that reason, and share
its fixed-width helpers so both kinds of page line up the same way.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.digest import Digest
from bayline.domain.documents_layout import WIDTH, amount_rows, pair, stamp
from bayline.domain.facilities import Facility
from bayline.domain.reminders import Reminder
from bayline.money import format_usd


def render_reminder(reminder: Reminder, *, facility: Facility, as_of: datetime) -> str:
    """Render one carrier's overdue balance as a letter an operator can send."""

    zone = facility.timezone
    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append(f"OVERDUE BALANCE {reminder.carrier.code}")
    lines.append(f"{facility.name} ({facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("To", f"{reminder.carrier.name} ({reminder.carrier.code})"))
    if reminder.carrier.contact_email:
        lines.append(pair("Contact", reminder.carrier.contact_email))
    lines.append(pair("As of", stamp(as_of, zone)))
    lines.append(pair("Oldest invoice", f"{reminder.oldest_days_late} days late"))
    lines.append("-" * WIDTH)
    lines.append(pair("Invoice and due date", "Outstanding", left_width=56))
    lines.append("-" * WIDTH)
    for row in reminder.lines:
        label = f"{row.number} due {stamp(row.due_at, zone)[:10]} ({row.days_late}d)"
        if row.promised_for is not None:
            label += f", promised {row.promised_for.isoformat()}"
        lines.extend(amount_rows(label, row.outstanding_cents))
    lines.append("=" * WIDTH)
    lines.append(pair("Total overdue", format_usd(reminder.total_cents), left_width=56))
    lines.extend(_credit_position(reminder))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def _credit_position(reminder: Reminder) -> list[str]:
    """The account's ceiling beside the bill, when the site set one.

    The letter chases one site's money, but the limit is a decision about the whole account, so
    a carrier already past it hears that here rather than on another page. An account with no
    limit says nothing: there is no ceiling to report against.
    """

    room = reminder.credit_room_cents
    if room is None:
        return []
    lines = ["-" * WIDTH]
    lines.append(
        pair("Owed on the account", format_usd(reminder.account_owed_cents), left_width=56)
    )
    lines.append(
        pair("Credit limit", format_usd(reminder.carrier.credit_limit_cents), left_width=56)
    )
    if room < 0:
        lines.append(pair("Past the limit by", format_usd(-room), left_width=56))
    else:
        lines.append(pair("Room left", format_usd(room), left_width=56))
    return lines


def render_digest(digest: Digest, *, as_of: datetime, zone: str) -> str:
    """Render the week as one page: where the money stands and what moved."""

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("WEEKLY DIGEST")
    lines.append(f"As of {stamp(as_of, zone)}")
    lines.append("=" * WIDTH)
    lines.append(pair("Outstanding", format_usd(digest.outstanding_cents), left_width=56))
    lines.append(pair("Overdue", format_usd(digest.overdue_cents), left_width=56))
    if digest.promised_cents:
        lines.append(pair("Promised this week", format_usd(digest.promised_cents), left_width=56))
    if digest.held_cents:
        lines.append(pair("Held on account", format_usd(digest.held_cents), left_width=56))
    if digest.calls_today:
        # The Monday page says how much work the morning list holds, so the week starts from
        # a number rather than from opening another report.
        lines.append(pair("Calls today", str(digest.calls_today), left_width=56))
    lines.append(pair("Trailers on site", str(digest.trailers_on_site), left_width=56))
    lines.append(pair("Disputes open", str(digest.disputes_open), left_width=56))
    if digest.over_limit:
        # A ceiling only checked when a bill goes out is discovered a week late, so the Monday
        # page names the accounts already past theirs, furthest past first.
        lines.append("-" * WIDTH)
        lines.append(pair("Over its limit", "Past by", left_width=56))
        lines.append("-" * WIDTH)
        for account in digest.over_limit:
            label = f"{account.code} ({format_usd(account.limit_cents)} limit)"
            lines.extend(amount_rows(label, account.past_by_cents))
    if digest.oldest_dispute_days:
        lines.append(pair("Oldest dispute", f"{digest.oldest_dispute_days} days", left_width=56))
    if digest.sites:
        lines.append("-" * WIDTH)
        lines.append(pair("Site", "Outstanding", left_width=56))
        lines.append("-" * WIDTH)
        for site in digest.sites:
            label = f"{site.facility.code} ({site.open_invoices} open)"
            lines.extend(amount_rows(label, site.outstanding_cents))
    if digest.late_carriers:
        lines.append("-" * WIDTH)
        lines.append(pair("Late carrier", "Overdue", left_width=56))
        lines.append("-" * WIDTH)
        for carrier in digest.late_carriers:
            label = (
                f"{carrier.code} {carrier.name} "
                f"({carrier.invoices} inv, {carrier.oldest_days_late}d)"
            )
            lines.extend(amount_rows(label, carrier.overdue_cents))
    movement = digest.movement
    lines.append("-" * WIDTH)
    lines.append(pair("Billed this week", format_usd(movement.billed_cents), left_width=56))
    lines.append(pair("Credited this week", format_usd(movement.credited_cents), left_width=56))
    lines.append(pair("Collected this week", format_usd(movement.collected_cents), left_width=56))
    lines.append(pair("Refunded this week", format_usd(movement.refunded_cents), left_width=56))
    if movement.written_off_cents:
        # Only when there is something to say: a page that always carries a zero invites
        # the reader to stop reading the line that matters.
        lines.append(
            pair("Written off this week", format_usd(movement.written_off_cents), left_width=56)
        )
    lines.append("=" * WIDTH)
    lines.append(pair("Net this week", format_usd(movement.net_cents), left_width=56))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"
