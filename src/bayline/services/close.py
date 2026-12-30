"""Closing a month at one site: the pages a bookkeeper files, written together.

A month is closed once, and it is closed from the same four answers every month: what is still
owed and how old it is, whose money the site is holding, what was credited, and what came in.
Each of those already has a report and a page; this module runs them for one month and writes
them into one folder with a cover that names the figures, so the month is a thing a site can
hand over rather than five commands somebody has to remember.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from bayline.domain.credits import CreditNote
from bayline.domain.documents_layout import WIDTH, amount_rows, pair
from bayline.domain.documents_ledger import render_aging
from bayline.domain.documents_lists import CreditNoteLine, render_credit_notes
from bayline.domain.documents_position import (
    render_held_by_carrier,
)
from bayline.domain.documents_position_rollups import (
    render_invoice_months,
)
from bayline.domain.facilities import Facility
from bayline.domain.held_money import HeldByCarrier
from bayline.domain.reports_money_aging import (
    AgingBucket,
)
from bayline.errors import validation_failure
from bayline.money import format_usd
from bayline.services.clock import utc_now
from bayline.services.credits_reports import (
    credits_by_month,
    list_credits,
)
from bayline.services.exchange_export_held import (
    export_aging,
)
from bayline.services.exchange_export_position import (
    export_held_by_carrier,
    export_invoice_months,
)
from bayline.services.invoicing_cuts import (
    invoice_months_report,
)
from bayline.services.payments_receipts import held_by_carrier
from bayline.services.reports_carriers import aging_report
from bayline.services.reports_refunds import cash_report
from bayline.store import repositories
from bayline.store.db import Database

MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)


@dataclass(frozen=True, slots=True)
class MonthWindow:
    """One calendar month as the site's own clock sees it: half-open ``[start, end)``."""

    start: datetime
    end: datetime
    label: str

    @property
    def last_instant(self) -> datetime:
        """The last instant of the month, which is what a balance is dated to."""

        return self.end - timedelta(microseconds=1)


def month_window(text: str, zone: str) -> MonthWindow:
    """Read ``YYYY-MM`` as a month in the site's zone, or refuse it by name.

    A month is read in the zone the site keeps its books in, so the last day of the month
    ends when that day ends where the site is, not in UTC.
    """

    parts = text.strip().split("-")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise ValueError(f"{text!r} is not a month; write it as YYYY-MM")
    year, month = int(parts[0]), int(parts[1])
    if not 1 <= month <= 12:
        raise ValueError(f"{text!r} is not a month; the month number runs from 1 to 12")
    site_zone = ZoneInfo(zone)
    start = datetime.combine(datetime(year, month, 1).date(), time.min, tzinfo=site_zone)
    end = (
        datetime.combine(datetime(year + 1, 1, 1).date(), time.min, tzinfo=site_zone)
        if month == 12
        else datetime.combine(datetime(year, month + 1, 1).date(), time.min, tzinfo=site_zone)
    )
    return MonthWindow(start=start, end=end, label=f"{year:04d}-{month:02d}")


@dataclass(frozen=True, slots=True)
class ClosePage:
    """One page of the close: the file it was written to and the figure it carries."""

    name: str
    path: Path
    headline: str


@dataclass(frozen=True, slots=True)
class ClosePack:
    """A closed month: the site, the window, the pages, and the four figures on the cover."""

    facility: Facility
    window: MonthWindow
    pages: tuple[ClosePage, ...]
    outstanding_cents: int
    held_cents: int
    credited_cents: int
    received_cents: int
    written_off_cents: int = 0
    # What carriers promised to pay on a day after the close. It is neither owed quietly
    # nor received: the site is waiting on a date it can name.
    promised_cents: int = 0


def month_has_started(window: MonthWindow, *, now: datetime) -> bool:
    """Whether the month has begun, in the site's own clock.

    A close is the record of a month that happened. The month still running can be closed -
    its pack is dated today and a site sometimes wants the figures so far - but a month that
    has not begun files a pack dated after today, which is a document a bookkeeper cannot
    defend and no report behind it can fill.
    """

    return window.start <= now


def close_month(
    database: Database, facility_id: str, *, window: MonthWindow, now: datetime | None = None
) -> ClosePack:
    """Work out a month's close for one site, without writing anything.

    Every figure comes from the report that already answers it - the aging buckets for what is
    owed, the held roll-up for whose money is on hand, the credit month for what was given
    back - so the close cannot disagree with the reports it is made of.

    A month that has not begun is refused here rather than by the command, because a close is
    the record of a month that happened: the single-site command, the all-sites batch and any
    caller added later all file the same pack, so the rule belongs where the pack is built.
    """

    if not month_has_started(window, now=now or utc_now()):
        raise validation_failure(
            "month",
            f"{window.label} has not begun; a close is the record of a month that happened",
        )
    facility = repositories.facilities.get(database, facility_id)
    as_of = window.last_instant
    aging = aging_report(database, facility_id, as_of=as_of)
    held = held_by_carrier(database, facility_id=facility_id, as_of=as_of)
    months = credits_by_month(
        database, facility_id, raised_after=window.start, raised_before=window.last_instant
    )
    billed = sum(
        month.billed_cents
        for month in invoice_months_report(database, facility_id, as_of=as_of, months=1)
    )
    pages = (
        ClosePage(
            name="aging.txt",
            path=Path("aging.txt"),
            headline=f"{format_usd(sum(bucket.total_cents for bucket in aging))} still owed",
        ),
        ClosePage(
            name="held.txt",
            path=Path("held.txt"),
            headline=f"{format_usd(sum(row.held_cents for row in held))} held on account",
        ),
        ClosePage(
            name="credits.txt",
            path=Path("credits.txt"),
            headline=f"{format_usd(sum(month.credited_cents for month in months))} credited",
        ),
        ClosePage(
            name="billed.txt",
            path=Path("billed.txt"),
            headline=f"{format_usd(billed)} billed",
        ),
    )
    received = cash_report(
        database, facility_id, start=window.start, end=window.end, kind="receipt"
    )
    return ClosePack(
        facility=facility,
        window=window,
        pages=pages,
        outstanding_cents=sum(bucket.total_cents for bucket in aging),
        held_cents=sum(row.held_cents for row in held),
        credited_cents=sum(month.credited_cents for month in months),
        received_cents=sum(row.amount_cents for row in received),
        written_off_cents=_written_off_in_month(database, facility_id, window=window),
        promised_cents=_promised_after(database, facility_id, window=window),
    )


def write_close_pack(
    database: Database, pack: ClosePack, out_dir: Path, *, zone: str, spreadsheets: bool = False
) -> tuple[Path, ...]:
    """Write the close into a folder and answer with the files it wrote, cover first.

    The folder is created when it is missing and left alone when it exists: a site that
    closes the same month twice overwrites the pages it already had rather than nesting a
    second copy inside the first.
    """

    out_dir.mkdir(parents=True, exist_ok=True)
    facility = pack.facility
    as_of = pack.window.last_instant
    aging = aging_report(database, facility.id, as_of=as_of)
    held = held_by_carrier(database, facility_id=facility.id, as_of=as_of)
    notes = list_credits(database, facility.id, raised_after=pack.window.start, raised_before=as_of)
    written: list[Path] = []
    for name, text in (
        ("aging.txt", render_aging(aging, facility=facility, as_of=as_of)),
        ("held.txt", render_held_by_carrier(held, facility=facility, as_of=as_of)),
        (
            "credits.txt",
            render_credit_notes(
                [_credit_line(database, note, zone) for note in notes],
                facility=facility,
                title=f"raised in {pack.window.label}",
            ),
        ),
        (
            "billed.txt",
            render_invoice_months(
                invoice_months_report(database, facility.id, as_of=as_of, months=1),
                facility=facility,
                as_of=as_of,
            ),
        ),
    ):
        target = out_dir / name
        target.write_text(text, encoding="utf-8")
        written.append(target)
    if spreadsheets:
        written.extend(_write_sheets(database, pack, out_dir, aging=aging, held=held, notes=notes))
    cover = out_dir / "cover.txt"
    cover.write_text(render_close_cover(pack), encoding="utf-8")
    return (cover, *written)


def _write_sheets(
    database: Database,
    pack: ClosePack,
    out_dir: Path,
    *,
    aging: list[AgingBucket],
    held: list[HeldByCarrier],
    notes: list[CreditNote],
) -> list[Path]:
    """Write the same three answers as spreadsheets, for the bookkeeper who loads them.

    Each file is written by the exporter the standalone command uses, so the sheet in the
    folder and the sheet from the command are the same file, not two shapes of one answer.
    """

    facility = pack.facility
    as_of = pack.window.last_instant
    written: list[Path] = []
    for name, text in (
        ("aging.csv", export_aging(database, facility.id, as_of=as_of)),
        ("held.csv", export_held_by_carrier(database, facility_id=facility.id, as_of=as_of)),
        (
            "billed.csv",
            export_invoice_months(
                invoice_months_report(database, facility.id, as_of=as_of, months=1)
            ),
        ),
    ):
        target = out_dir / name
        target.write_text(text, encoding="utf-8")
        written.append(target)
    return written


def render_close_cover(pack: ClosePack) -> str:
    """Render the cover of a close: the month, the four figures, and what is in the folder.

    The cover is the first thing in the folder on purpose. Whoever opens it sees what the
    month came to before reading a single page, and the pages it lists are the pages that
    were written beside it.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONTH CLOSE")
    lines.append(f"{pack.facility.name} ({pack.facility.code})")
    lines.append("=" * WIDTH)
    lines.append(pair("Month", pack.window.label))
    lines.append(
        pair(
            "From",
            pack.window.start.date().isoformat(),
        )
    )
    lines.append(pair("To", pack.window.last_instant.date().isoformat()))
    lines.append("-" * WIDTH)
    lines.append(pair("Still owed at the close", format_usd(pack.outstanding_cents)))
    lines.append(pair("Money held on account", format_usd(pack.held_cents)))
    lines.append(pair("Credited in the month", format_usd(pack.credited_cents)))
    lines.append(pair("Received in the month", format_usd(pack.received_cents)))
    if pack.written_off_cents:
        # A month that gave up on a debt says so on the cover: the four figures beside it
        # would otherwise read as if the money simply came in.
        lines.append(pair("Written off in the month", format_usd(pack.written_off_cents)))
    if pack.promised_cents:
        # A promise for a day after the close is not money the month made, but it is the
        # first thing the next month is waiting for, so the cover names it.
        lines.append(pair("Promised for after the close", format_usd(pack.promised_cents)))
    lines.append("-" * WIDTH)
    lines.append("In this folder")
    for page in pack.pages:
        lines.append(pair(f"  {page.name}", page.headline))
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def _credit_line(database: Database, note: CreditNote, zone: str) -> CreditNoteLine:
    """One note as the sheet's line, dated in the site's clock."""

    invoice = repositories.invoices.get(database, note.invoice_id)
    return CreditNoteLine(
        number=note.number,
        raised_on=_stamp(note.created_at, zone),
        amount_cents=note.amount_cents,
        tax_cents=note.tax_cents,
        reason=note.reason,
        invoice_number=invoice.number,
        reversed_on=None if note.reversed_at is None else _stamp(note.reversed_at, zone),
    )


def _stamp(moment: datetime, zone: str) -> str:
    return moment.astimezone(ZoneInfo(zone)).date().isoformat()


@dataclass(frozen=True, slots=True)
class SiteClose:
    """One site's close, with the folder it belongs in."""

    pack: ClosePack
    folder: str


def close_all_sites(
    database: Database, *, window: MonthWindow, now: datetime | None = None
) -> list[SiteClose]:
    """Work out the month's close for every site, in the order the sites are kept.

    A group that runs more than one yard closes them together, and the folders are named by the
    site code so the pack can be filed without a key. Each site's figures come from its own
    close, so the portfolio total is the sum of what the sites say, not a second calculation.
    """

    return [
        SiteClose(
            pack=close_month(database, facility.id, window=window, now=now),
            folder=facility.code,
        )
        for facility in repositories.facilities.list_all(database)
    ]


def write_portfolio_close(
    database: Database, closes: list[SiteClose], out_dir: Path, *, zone: str
) -> tuple[Path, ...]:
    """Write every site's close into its own folder, with a cover comparing the sites."""

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for close in closes:
        written.extend(write_close_pack(database, close.pack, out_dir / close.folder, zone=zone))
    cover = out_dir / "cover.txt"
    cover.write_text(render_portfolio_cover(closes), encoding="utf-8")
    return (cover, *written)


def render_portfolio_cover(closes: list[SiteClose]) -> str:
    """Render the cover of a group's close: each site's figures, and the group's total.

    The cover is read first and it answers the one question a group asks about a month - what
    each yard did, and what the yards did together - before anyone opens a site's folder.
    """

    lines: list[str] = []
    lines.append("=" * WIDTH)
    lines.append("MONTH CLOSE, EVERY SITE")
    lines.append("=" * WIDTH)
    if closes:
        lines.append(pair("Month", closes[0].pack.window.label))
    lines.append("-" * WIDTH)
    lines.append(pair("Site", "Still owed", left_width=52))
    lines.append("-" * WIDTH)
    for close in closes:
        label = (
            f"{close.folder} {close.pack.facility.name} "
            f"({format_usd(close.pack.credited_cents)} credited, "
            f"{format_usd(close.pack.received_cents)} received)"
        )
        lines.extend(amount_rows(label, close.pack.outstanding_cents))
    lines.append("-" * WIDTH)
    lines.append(pair("Sites", str(len(closes)), left_width=52))
    lines.append("=" * WIDTH)
    lines.append(
        pair(
            "Still owed",
            format_usd(sum(close.pack.outstanding_cents for close in closes)),
            left_width=52,
        )
    )
    lines.append(
        pair(
            "Money held",
            format_usd(sum(close.pack.held_cents for close in closes)),
            left_width=52,
        )
    )
    lines.append(
        pair(
            "Credited",
            format_usd(sum(close.pack.credited_cents for close in closes)),
            left_width=52,
        )
    )
    lines.append(
        pair(
            "Received",
            format_usd(sum(close.pack.received_cents for close in closes)),
            left_width=52,
        )
    )
    lines.append("=" * WIDTH)
    return "\n".join(lines) + "\n"


def _written_off_in_month(database: Database, facility_id: str, *, window: MonthWindow) -> int:
    """What the site stopped carrying inside the month it is closing."""

    return sum(
        row.amount_cents
        for row in repositories.write_offs.list_for_facility(database, facility_id)
        if window.start <= row.written_at < window.end and row.reversed_at is None
    )


def _promised_after(database: Database, facility_id: str, *, window: MonthWindow) -> int:
    """What carriers promised to pay on a day on or after the close.

    The promised day is the site's own calendar day, so the month's last day is compared to
    it directly instead of through an instant.
    """

    last_day = window.end.date()
    return sum(
        row.amount_cents
        for row in repositories.promises.list_for_facility(database, facility_id)
        if row.state == "open" and row.promised_for >= last_day
    )
