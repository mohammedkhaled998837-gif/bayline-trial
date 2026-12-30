"""The two invoice commands that write a document rather than read a record.

`invoice document` renders one invoice as the page a carrier receives, and
`invoice remind` writes an overdue letter for each carrier that owes. Both put a
file on disk, which is why they are apart from the commands that answer a question.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    day_text,
    local_instant,
    money,
    non_negative_int,
    repositories,
    table,
    write_json,
    write_new,
    write_page,
)
from bayline.cli.render import dump
from bayline.domain.documents import render_invoice
from bayline.domain.facilities import Facility
from bayline.domain.notice_pages import render_reminder
from bayline.domain.payments import Payment
from bayline.domain.reminders import Reminder
from bayline.services.reminders import overdue_reminders
from bayline.store.db import Database


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the invoice commands that write a page."""

    document = actions.add_parser("document", help="render the invoice as a page to send")
    document.add_argument("--id", required=True, dest="invoice_id")
    document.add_argument("--out", default=None, help="write it to this file instead of stdout")
    document.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    document.set_defaults(handler=_document)

    remind = actions.add_parser(
        "remind", help="write an overdue letter for every carrier that owes"
    )
    remind.add_argument("--facility", required=True, dest="facility_id")
    remind.add_argument("--as-of", required=True, dest="as_of")
    remind.add_argument(
        "--carrier", default=None, dest="carrier_id", help="write one carrier's letter only"
    )
    remind.add_argument(
        "--min-days",
        default="0",
        type=non_negative_int,
        dest="min_days",
        help="skip accounts whose oldest bill is not this late yet",
    )
    remind.add_argument(
        "--out",
        default=None,
        help="directory for the letters; defaults to $BAYLINE_REMINDER_DIR",
    )
    remind.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace a letter that is already in the folder",
    )
    remind.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="say which letters would go out, and write nothing",
    )
    remind.add_argument(
        "--ignore-promises",
        action="store_true",
        dest="ignore_promises",
        help="chase even the bills a carrier promised to pay on a day still ahead",
    )
    remind.add_argument(
        "--show",
        action="store_true",
        dest="show",
        help="print one carrier's letter instead of writing it",
    )
    remind.set_defaults(handler=_remind)


def _document(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    invoice = repositories.invoices.get(context.database, args.invoice_id)
    page = render_invoice(
        invoice,
        facility=repositories.facilities.get(context.database, invoice.facility_id),
        carrier=repositories.carriers.get(context.database, invoice.carrier_id),
        credit_notes=repositories.credit_notes.list_for_invoice(context.database, invoice.id),
        payments=_applied_receipts(context.database, invoice.id),
    )
    return write_page(
        out, page, args.out, f"wrote invoice {invoice.number}", force=getattr(args, "force", False)
    )


def _applied_receipts(database: Database, invoice_id: str) -> list[Payment]:
    """The receipts on one invoice, each carrying what it applied to this bill.

    The page prints what the money did to this invoice, not the size of the cheque: a receipt
    written for more than the bill settles the bill by the amount allocated, and showing the
    whole cheque twice made the page subtract more than the carrier ever owed.
    """

    applied = dict(repositories.payment_allocations.for_invoice(database, invoice_id))
    return [
        replace(receipt, amount_cents=applied[receipt.id])
        for receipt in repositories.payments.list_for_invoice(database, invoice_id)
        if applied.get(receipt.id)
    ]


@dataclass(frozen=True)
class ReminderLetter:
    """One letter written to disk, as the command reports it."""

    carrier: str
    invoices: int
    total_cents: int
    path: str


@dataclass(frozen=True)
class LetterPreview:
    """One letter a dry run would write, as the run reports it."""

    carrier: str
    invoices: int
    total_cents: int
    oldest_days_late: int
    file: str


def _letter_name(reminder: Reminder, as_of: datetime, zone: str) -> str:
    """The file one carrier's letter is written to, named by the day the site is on."""

    return f"{reminder.carrier.code}-reminder-{day_text(as_of, zone)}.txt"


def _show_letter(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    facility: Facility,
    as_of: datetime,
    reminders: list[Reminder],
) -> int:
    """Print one carrier's letter, so it can be read before it is sent."""

    if args.carrier_id is None:
        raise ValidationError("give --carrier with --show to say whose letter to print")
    if not reminders:
        out.write(
            f"nothing overdue for that carrier at {facility.code} "
            f"as of {day_text(as_of, context.zone)}\n"
        )
        return int(ExitStatus.OK)
    out.write(render_reminder(reminders[0], facility=facility, as_of=as_of))
    return int(ExitStatus.OK)


def _remind_preview(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    as_of: datetime,
    reminders: list[Reminder],
) -> int:
    """Say which letters a run would write, and write none of them."""

    letters = [
        LetterPreview(
            carrier=reminder.carrier.code,
            invoices=len(reminder.lines),
            total_cents=reminder.total_cents,
            oldest_days_late=reminder.oldest_days_late,
            file=_letter_name(reminder, as_of, context.zone),
        )
        for reminder in reminders
    ]
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "as_of": as_of.isoformat(),
                "letters": [asdict(row) for row in letters],
            },
        )
    if not letters:
        out.write(
            f"nothing overdue as of {day_text(as_of, context.zone)}, so no letter would go out\n"
        )
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "INVOICES", "OVERDUE", "OLDEST", "FILE"),
            [
                (
                    row.carrier,
                    str(row.invoices),
                    money(row.total_cents),
                    f"{row.oldest_days_late}d",
                    row.file,
                )
                for row in letters
            ],
        )
        + "\n"
    )
    out.write(f"would write {len(letters)} letter(s); nothing written\n")
    return int(ExitStatus.OK)


def _remind(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    facility = repositories.facilities.get(context.database, args.facility_id)
    as_of = local_instant(context, args.as_of)
    reminders = overdue_reminders(
        context.database,
        args.facility_id,
        as_of=as_of,
        carrier_id=args.carrier_id,
        min_days_late=args.min_days,
        honour_promises=not args.ignore_promises,
    )
    if args.show:
        return _show_letter(context, args, out, facility, as_of, reminders)
    if args.dry_run:
        return _remind_preview(context, args, out, as_of, reminders)
    if args.out is None and not os.environ.get("BAYLINE_REMINDER_DIR"):
        raise ValidationError("give --out or set BAYLINE_REMINDER_DIR for the letters")
    directory = Path(args.out or os.environ["BAYLINE_REMINDER_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    written: list[ReminderLetter] = []
    for reminder in reminders:
        page = render_reminder(reminder, facility=facility, as_of=as_of)
        target = directory / _letter_name(reminder, as_of, context.zone)
        write_new(target, page, force=args.force)
        target.chmod(0o600)
        written.append(
            ReminderLetter(
                carrier=reminder.carrier.code,
                invoices=len(reminder.lines),
                total_cents=reminder.total_cents,
                path=str(target),
            )
        )
    if context.as_json:
        out.write(
            dump({"as_of": as_of.isoformat(), "letters": [asdict(row) for row in written]}) + "\n"
        )
        return int(ExitStatus.OK)
    if not written:
        out.write(f"nothing overdue at {facility.code} as of {day_text(as_of, context.zone)}\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ["carrier", "invoices", "overdue"],
            [[row.carrier, str(row.invoices), money(row.total_cents)] for row in written],
        )
        + "\n"
    )
    out.write(f"wrote {len(written)} letter(s) to {directory}\n")
    return int(ExitStatus.OK)
