"""Dispute commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.disputes_pending import _pending, _rows, payload
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    moment,
    money,
    repositories,
    write_json,
    write_page,
)
from bayline.cli.parsing import cents
from bayline.cli.render import dump, emit_line
from bayline.domain.disputes import Dispute
from bayline.domain.documents_lists import (
    DisputeHistoryLine,
    render_invoice_disputes,
)
from bayline.services.disputes import (
    accept_dispute,
    list_disputes,
    open_dispute,
    reject_dispute,
    withdraw_dispute,
)
from bayline.services.disputes_rollups import (
    plan_acceptance,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``dispute`` command group."""

    group = subparsers.add_parser("dispute", help="handle carrier objections to invoices")
    actions = group.add_subparsers(dest="dispute_command", metavar="ACTION")

    open_one = actions.add_parser("open", help="record an objection to an invoice or line")
    open_one.add_argument("--invoice", required=True, dest="invoice_id")
    open_one.add_argument("--line", default=None, dest="invoice_line_id")
    open_one.add_argument("--reason", required=True)
    open_one.set_defaults(handler=_open)

    listing = actions.add_parser("list", help="list the disputes on one invoice")
    listing.add_argument("--invoice", required=True, dest="invoice_id")
    listing.add_argument(
        "--out", default=None, help="write the objections on the invoice as a page to send"
    )
    listing.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    listing.set_defaults(handler=_list)

    pending = actions.add_parser("pending", help="list every dispute still open")
    pending.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    pending.add_argument("--facility", default=None, dest="facility_id", help="only this site")
    pending.add_argument(
        "--as-of",
        default=None,
        dest="as_of",
        help="count how long each objection has waited to this day, not to today",
    )
    pending.add_argument(
        "--by-carrier",
        action="store_true",
        dest="by_carrier",
        help="roll the open objections up per carrier",
    )
    pending.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="roll the open objections up by the month they were raised in",
    )
    pending.add_argument(
        "--out", default=None, help="write the open objections as the sheet the office works down"
    )
    pending.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    pending.add_argument(
        "--export", default=None, dest="export_path", help="write the open objections as CSV"
    )
    pending.set_defaults(handler=_pending)

    accept_one = actions.add_parser("accept", help="accept a dispute and credit the carrier")
    accept_one.add_argument("--id", required=True, dest="dispute_id")
    accept_one.add_argument("--credit", required=True, type=cents)
    accept_one.add_argument("--note", default=None)
    accept_one.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what accepting would leave owing, and change nothing",
    )
    accept_one.set_defaults(handler=_accept)

    reject_one = actions.add_parser("reject", help="reject a dispute")
    reject_one.add_argument("--id", required=True, dest="dispute_id")
    reject_one.add_argument("--note", default=None)
    reject_one.set_defaults(handler=_reject)

    withdraw_one = actions.add_parser("withdraw", help="record that the carrier withdrew")
    withdraw_one.add_argument("--id", required=True, dest="dispute_id")
    withdraw_one.set_defaults(handler=_withdraw)


def _open(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    dispute = open_dispute(
        context.database,
        invoice_id=args.invoice_id,
        invoice_line_id=args.invoice_line_id,
        reason=args.reason,
        actor=context.actor,
    )
    return emit_line(out, _line(dispute, context.as_json))


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    disputes = list_disputes(context.database, args.invoice_id)
    if args.out is not None:
        invoice = repositories.invoices.get(context.database, args.invoice_id)
        page = render_invoice_disputes(
            [
                DisputeHistoryLine(
                    opened_on=moment(dispute.opened_at, context.zone),
                    status=dispute.status,
                    reason=dispute.reason,
                    credit_cents=dispute.credit_cents,
                    note=dispute.resolution_note,
                )
                for dispute in disputes
            ],
            invoice_number=invoice.number,
            carrier_name=repositories.carriers.get(context.database, invoice.carrier_id).name,
            zone=context.zone,
            facility=repositories.facilities.get(context.database, invoice.facility_id),
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the objections on the invoice",
            force=getattr(args, "force", False),
        )
    return _rows(context, out, disputes)


def _accept(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.dry_run:
        return _accept_preview(context, args, out)
    dispute = accept_dispute(
        context.database,
        args.dispute_id,
        credit_cents=args.credit,
        note=args.note,
        actor=context.actor,
    )
    return _one(context, out, dispute)


def _accept_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Say what accepting the objection would leave owing, without recording it."""

    plan = plan_acceptance(context.database, args.dispute_id, credit_cents=args.credit)
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "dispute_id": plan.dispute.id,
                "invoice": plan.invoice.number,
                "contested_cents": plan.contested_cents,
                "credit_cents": plan.credit_cents,
                "owed_after_cents": plan.owed_after_cents,
                "reopens": plan.reopens,
            },
        )
    out.write(
        f"would credit {money(plan.credit_cents)} against {plan.invoice.number} "
        f"of {money(plan.contested_cents)} contested: it would owe "
        f"{money(plan.owed_after_cents)}"
        f"{' and go back to issued' if plan.reopens else ''}; nothing changed\n"
    )
    return int(ExitStatus.OK)


def _reject(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    dispute = reject_dispute(context.database, args.dispute_id, note=args.note, actor=context.actor)
    return _one(context, out, dispute)


def _withdraw(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    return _one(
        context, out, withdraw_dispute(context.database, args.dispute_id, actor=context.actor)
    )


def _one(context: Context, out: TextIO, dispute: Dispute) -> int:
    """Write one dispute, whatever just happened to it."""

    return emit_line(out, _line(dispute, context.as_json))


def _line(dispute: Dispute, as_json: bool) -> str:
    if as_json:
        return dump(payload(dispute))
    credit = "" if dispute.credit_cents is None else f", credit {money(dispute.credit_cents)}"
    return f"dispute {dispute.id} is {dispute.status}{credit}"
