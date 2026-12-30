"""Invoice commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import (
    invoice_pages,
    invoice_views,
    invoices_actions,
)
from bayline.cli.commands.invoices_readers import _history, _list
from bayline.cli.commands.kit import Context, ExitStatus, local_instant, non_negative_int
from bayline.domain.invoicing import INVOICE_STATUSES
from bayline.services.invoice_planning import plan_invoice
from bayline.services.invoicing import (
    draft_invoice,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``invoice`` command group."""

    group = subparsers.add_parser("invoice", help="draft, issue and void carrier invoices")
    actions = group.add_subparsers(dest="invoice_command", metavar="ACTION")

    draft = actions.add_parser("draft", help="bill every completed visit in a period")
    draft.add_argument("--facility", required=True, dest="facility_id")
    draft.add_argument("--carrier", required=True, dest="carrier_id")
    draft.add_argument("--start", required=True, dest="period_start")
    draft.add_argument("--end", required=True, dest="period_end")
    draft.add_argument(
        "--tax-bps",
        default=0,
        type=non_negative_int,
        help="sales tax in basis points, e.g. 825 for 8.25%%",
    )
    draft.add_argument(
        "--dry-run",
        action="store_true",
        help="show what the invoice would say without writing it",
    )
    draft.set_defaults(handler=_draft)

    _readers(actions)

    issue = actions.add_parser("issue", help="issue a draft invoice")
    issue.add_argument("--id", required=True, dest="invoice_id")
    issue.add_argument(
        "--term",
        default=None,
        type=int,
        help="payment term in days for this invoice, when it is not the default",
    )
    issue.add_argument(
        "--apply-held",
        action="store_true",
        dest="apply_held",
        help="put the carrier's money on account against the new invoice",
    )
    issue.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="say what issuing would do, and whether the credit limit would stop it",
    )
    issue.set_defaults(handler=invoices_actions.issue)

    invoice_pages.register(actions)

    pay = actions.add_parser("pay", help="record money received against an invoice")
    pay.add_argument("--id", required=True, dest="invoice_id")
    pay.add_argument(
        "--amount",
        default=None,
        help="how much arrived; leave it out to settle what is still outstanding",
    )
    pay.add_argument("--reference", default=None, help="the bank reference for the receipt")
    pay.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what the payment would leave owing, and change nothing",
    )
    pay.set_defaults(handler=invoices_actions.pay)

    void = actions.add_parser("void", help="void an invoice raised in error")
    void.add_argument("--id", required=True, dest="invoice_id")
    void.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what the void would do, and change nothing",
    )
    void.set_defaults(handler=invoices_actions.void)

    _register_write_off(actions)
    _register_promise(actions)


def _readers(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The commands that only read an invoice back."""

    listing = actions.add_parser("list", help="list invoices at a facility")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.add_argument("--carrier", default=None, dest="carrier_id")
    listing.add_argument("--status", default=None, choices=INVOICE_STATUSES)
    listing.add_argument(
        "--due-before", default=None, dest="due_before", help="only invoices due by this day"
    )
    listing.add_argument(
        "--due-after", default=None, dest="due_after", help="only invoices due on or after this day"
    )
    listing.add_argument(
        "--by-carrier",
        action="store_true",
        dest="by_carrier",
        help="what each carrier was billed, with what it still owes",
    )
    listing.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="what was billed in each of the last months, with what is still owed",
    )
    listing.add_argument(
        "--months",
        default="6",
        help="how many months the trend covers, ending at --as-of's month",
    )
    listing.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="what was billed in each of the last quarters, with what is still owed",
    )
    listing.add_argument(
        "--quarters",
        default="4",
        help="how many quarters the trend covers, ending at --as-of's quarter",
    )
    listing.add_argument(
        "--as-of",
        default=None,
        dest="as_of",
        help="the day the outstanding figures are read at, for --by-month",
    )
    listing.add_argument("--out", default=None, help="write the list as a sheet instead of a table")
    listing.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    listing.add_argument("--export", default=None, dest="export_path", help="write the list as CSV")
    listing.set_defaults(handler=_list)

    show = actions.add_parser("show", help="show one invoice with its lines")
    show.add_argument("--id", required=True, dest="invoice_id")
    show.set_defaults(handler=invoices_actions.show)

    history = actions.add_parser("history", help="everything that changed what one invoice owes")
    history.add_argument("--id", required=True, dest="invoice_id")
    history.add_argument(
        "--out", default=None, help="write the trail as a page to send instead of a table"
    )
    history.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    history.add_argument(
        "--export", default=None, dest="export_path", help="write the trail as CSV"
    )
    history.set_defaults(handler=_history)


def _draft(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        plan = plan_invoice(
            context.database,
            facility_id=args.facility_id,
            carrier_id=args.carrier_id,
            period_start=local_instant(context, args.period_start),
            period_end=local_instant(context, args.period_end),
            tax_basis_points=args.tax_bps,
        )
        out.write(invoice_views.plan_summary(plan, context.as_json) + "\n")
        return int(ExitStatus.OK)
    invoice = draft_invoice(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        period_start=local_instant(context, args.period_start),
        period_end=local_instant(context, args.period_end),
        tax_basis_points=args.tax_bps,
        actor=context.actor,
    )
    out.write(invoice_views.summary(invoice, context.as_json, zone=context.zone) + "\n")
    return int(ExitStatus.OK)


def _register_write_off(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``invoice write-off``: the command that records a dead debt."""

    write_off = actions.add_parser(
        "write-off", help="stop carrying part of what an invoice still owes"
    )
    write_off.add_argument("--id", required=True, dest="invoice_id")
    write_off.add_argument("--amount", required=True)
    write_off.add_argument("--reason", required=True, help="why the money is not coming")
    write_off.add_argument(
        "--written-at",
        default=None,
        dest="written_at",
        help="the day the decision was taken, when it is not today",
    )
    write_off.set_defaults(handler=invoices_actions.write_off)

    undo = actions.add_parser("write-off-reverse", help="put a written-off debt back on the books")
    undo.add_argument("--id", required=True, dest="write_off_id")
    undo.add_argument("--reason", required=True, help="why the debt is alive again")
    undo.set_defaults(handler=invoices_actions.reverse_write_off)


def _register_promise(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the commands that record what a carrier promised, and how it ended."""

    promise = actions.add_parser("promise", help="record the day a carrier said it would pay")
    promise.add_argument("--id", required=True, dest="invoice_id")
    promise.add_argument("--amount", required=True)
    promise.add_argument(
        "--for", required=True, dest="promised_for", help="the day it said the money arrives"
    )
    promise.add_argument("--note", default="", help="what the carrier said with it")
    promise.set_defaults(handler=invoices_actions.promise)

    kept = actions.add_parser("promise-keep", help="record that the money arrived on the day")
    kept.add_argument("--id", required=True, dest="promise_id")
    kept.set_defaults(handler=invoices_actions.promise_kept)

    broken = actions.add_parser("promise-break", help="record that the promised day passed")
    broken.add_argument("--id", required=True, dest="promise_id")
    broken.add_argument("--reason", required=True, help="what the carrier did instead")
    broken.set_defaults(handler=invoices_actions.promise_broken)

    listing = actions.add_parser("promises", help="the days a carrier promised to pay a bill")
    listing.add_argument("--id", required=True, dest="invoice_id")
    listing.set_defaults(handler=invoices_actions.promises)
