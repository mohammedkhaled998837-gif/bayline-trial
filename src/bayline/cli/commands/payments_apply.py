"""The commands that spend money a carrier already holds.

Settling, spreading a remainder and taking money back off an invoice all move the same
receipt, and they all answer the same question first: what would this leave owing. They
live together so the dry-run previews sit next to the writes they describe.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    money,
    repositories,
    write_json,
)
from bayline.cli.commands.payments_receipt import _spread, _unapply
from bayline.services.billing import outstanding_cents as outstanding
from bayline.services.payments_settle import (
    settle_carrier,
    settle_carrier_preview,
    settle_invoice,
    settle_invoice_preview,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``settle``, ``spread`` and ``unapply`` actions."""

    settle = actions.add_parser(
        "settle", help="pay invoices from the money their carrier already holds"
    )
    settle.add_argument("--invoice", dest="invoice_id", help="settle this one invoice")
    settle.add_argument("--carrier", dest="carrier_id", help="settle every open invoice it can pay")
    settle.add_argument("--facility", dest="facility_id", help="only this site's invoices")
    settle.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what the money on account would settle, and change nothing",
    )
    settle.set_defaults(handler=_settle)

    spread = actions.add_parser(
        "spread", help="apply a receipt's remainder to the carrier's oldest open invoices"
    )
    spread.add_argument("--id", required=True, dest="payment_id")
    spread.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show which invoices the money would settle, and change nothing",
    )
    spread.set_defaults(handler=_spread)

    unapply = actions.add_parser("unapply", help="take part of a receipt back off an invoice")
    unapply.add_argument("--id", required=True, dest="payment_id")
    unapply.add_argument("--invoice", required=True, dest="invoice_id")
    unapply.add_argument("--amount", required=True, help="how much to take off")
    unapply.add_argument("--reason", required=True)
    unapply.add_argument(
        "--dry-run",
        action="store_true",
        dest="dry_run",
        help="show what taking the money off would leave owing, and change nothing",
    )
    unapply.set_defaults(handler=_unapply)


def _settle(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if (args.invoice_id is None) == (args.carrier_id is None):
        raise ValidationError("give exactly one of --invoice or --carrier")
    if args.dry_run:
        return _settle_preview(context, args, out)
    if args.carrier_id is not None:
        return _settle_carrier(context, args, out)
    applied = settle_invoice(context.database, args.invoice_id, actor=context.actor)
    invoice = repositories.invoices.get(context.database, args.invoice_id)
    if context.as_json:
        return write_json(
            out,
            {
                "invoice_id": invoice.id,
                "number": invoice.number,
                "status": invoice.status,
                "applied": [
                    {"payment_id": payment_id, "amount_cents": amount_cents}
                    for payment_id, amount_cents in applied
                ],
                "outstanding_cents": outstanding(context.database, args.invoice_id),
            },
        )
    for payment_id, amount_cents in applied:
        out.write(f"{payment_id}: {money(amount_cents)}\n")
    out.write(
        f"settled from {len(applied)} receipt(s); {invoice.number} is {invoice.status} "
        f"with {money(outstanding(context.database, args.invoice_id))} left\n"
    )
    return int(ExitStatus.OK)


def _settle_preview(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.carrier_id is not None:
        planned = settle_carrier_preview(
            context.database, args.carrier_id, facility_id=args.facility_id
        )
        if context.as_json:
            return write_json(
                out,
                {
                    "dry_run": True,
                    "invoices": [
                        {
                            "invoice_id": invoice_id,
                            "number": repositories.invoices.get(
                                context.database, invoice_id
                            ).number,
                            "amount_cents": sum(amount for _receipt, amount in plan),
                            "receipts": len(plan),
                        }
                        for invoice_id, plan in planned
                    ],
                },
            )
        if not planned:
            out.write("nothing on account would settle an invoice\n")
            return int(ExitStatus.OK)
        for invoice_id, plan in planned:
            number = repositories.invoices.get(context.database, invoice_id).number
            out.write(f"{number}: {money(sum(amount for _receipt, amount in plan))}\n")
        out.write(
            f"would settle {len(planned)} invoice(s); nothing changed\n",
        )
        return int(ExitStatus.OK)
    plan = settle_invoice_preview(context.database, args.invoice_id)
    number = repositories.invoices.get(context.database, args.invoice_id).number
    if context.as_json:
        return write_json(
            out,
            {
                "dry_run": True,
                "number": number,
                "applied": [
                    {"payment_id": payment_id, "amount_cents": amount_cents}
                    for payment_id, amount_cents in plan
                ],
            },
        )
    for payment_id, amount_cents in plan:
        out.write(f"{payment_id}: {money(amount_cents)}\n")
    out.write(f"would settle {number} from {len(plan)} receipt(s); nothing changed\n")
    return int(ExitStatus.OK)


def _settle_carrier(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    settled = settle_carrier(
        context.database,
        args.carrier_id,
        facility_id=args.facility_id,
        actor=context.actor,
    )
    rows = [
        (
            repositories.invoices.get(context.database, invoice_id).number,
            sum(amount_cents for _payment_id, amount_cents in plan),
            len(plan),
            invoice_id,
        )
        for invoice_id, plan in settled
    ]
    if context.as_json:
        return write_json(
            out,
            {
                "invoices": [
                    {
                        "invoice_id": invoice_id,
                        "number": number,
                        "amount_cents": amount_cents,
                        "receipts": receipts,
                    }
                    for number, amount_cents, receipts, invoice_id in rows
                ],
                "total_cents": sum(amount_cents for _number, amount_cents, _r, _i in rows),
            },
        )
    for number, amount_cents, receipts, _invoice_id in rows:
        out.write(f"{number}: {money(amount_cents)} from {receipts} receipt(s)\n")
    out.write(f"settled {len(rows)} invoice(s)\n")
    return int(ExitStatus.OK)
