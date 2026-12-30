"""The remittance advices: what one carrier paid in a period, and the page it is sent as.

A remittance is the list a carrier's accounts payable matches its own ledger against, and the
advice page is the document that carries it. Both read the same receipts, so they sit together
here and the receipt screen stays in `payment_views.py`.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    moment,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.payment_views import arrival, window_words
from bayline.domain.documents import (
    render_carrier_remittance,
    render_remittance,
)
from bayline.domain.remittance import Remittance
from bayline.services.exchange_export_advice import export_carrier_remittance, export_remittance
from bayline.services.payments_receipts import (
    remittance_for,
    remittances_for_carrier,
)


def carrier_remittances(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Every receipt one carrier sent in a window, as one advice."""
    reports_shared.one_output(args)

    if args.facility_id is None or args.carrier_id is None:
        raise ValidationError("give --by-carrier with --facility and --carrier")
    after, before = arrival(context, args.after), arrival(context, args.before)
    if after is not None and before is not None and after > before:
        raise ValidationError("--after is later than --before, so no receipt could fall inside")
    if args.export_path is not None:
        return write_page(
            out,
            export_carrier_remittance(
                context.database,
                args.facility_id,
                args.carrier_id,
                after=after,
                before=before,
            ),
            args.export_path,
            "wrote the carrier's remittance rows",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_carrier_remittance(
            remittances_for_carrier(
                context.database,
                args.facility_id,
                args.carrier_id,
                after=after,
                before=before,
            ),
            facility=repositories.facilities.get(context.database, args.facility_id),
            carrier=repositories.carriers.get(context.database, args.carrier_id),
            window=window_words(context, after, before),
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the carrier's remittance summary",
            force=getattr(args, "force", False),
        )
    advices = remittances_for_carrier(
        context.database,
        args.facility_id,
        args.carrier_id,
        after=after,
        before=before,
    )
    if context.as_json:
        return write_json(out, [_advice_payload(advice) for advice in advices])
    if not advices:
        out.write("this carrier paid nothing in this window\n")
        return int(ExitStatus.OK)
    _write_advices(context, out, advices)
    return int(ExitStatus.OK)


def _advice_payload(advice: Remittance) -> dict[str, object]:
    """One receipt's advice as JSON, with the invoices it touched by number."""

    return {
        "payment_id": advice.payment_id,
        "reference": advice.reference,
        "received_at": advice.received_at.isoformat(),
        "amount_cents": advice.amount_cents,
        "applied_cents": advice.applied_cents,
        "unapplied_cents": advice.unapplied_cents,
        "invoices": [line.number for line in advice.lines],
    }


def _write_advices(context: Context, out: TextIO, advices: list[Remittance]) -> None:
    """The carrier's receipts as a table and the three figures under it."""

    out.write(
        table(
            ("ARRIVED", "REFERENCE", "AMOUNT", "APPLIED", "UNAPPLIED", "INVOICES"),
            [
                (
                    moment(advice.received_at, context.zone),
                    advice.reference,
                    money(advice.amount_cents),
                    money(advice.applied_cents),
                    money(advice.unapplied_cents),
                    str(len(advice.lines)),
                )
                for advice in advices
            ],
        )
        + "\n"
    )
    out.write(
        f"{len(advices)} receipts, {money(sum(advice.amount_cents for advice in advices))} in, "
        f"{money(sum(advice.unapplied_cents for advice in advices))} not yet on an invoice\n"
    )


def remittance(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What one payment settled, or the advice for a carrier's window."""
    reports_shared.one_output(args)

    if args.by_carrier:
        return carrier_remittances(context, args, out)
    if args.payment_id is None:
        raise ValidationError("give --id, or --by-carrier with --facility and --carrier")
    if args.export_path is not None:
        return write_page(
            out,
            export_remittance(context.database, args.payment_id),
            args.export_path,
            "wrote the remittance advice",
            force=getattr(args, "force", False),
        )
    advice = remittance_for(context.database, args.payment_id)
    receipt = repositories.payments.get(context.database, args.payment_id)
    if args.out is not None:
        page = render_remittance(
            advice,
            facility=repositories.facilities.get(context.database, receipt.facility_id),
            carrier=repositories.carriers.get(context.database, receipt.carrier_id),
        )
        return write_page(
            out, page, args.out, "wrote the remittance advice", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            {
                "payment_id": advice.payment_id,
                "reference": advice.reference,
                "received_at": advice.received_at.isoformat(),
                "amount_cents": advice.amount_cents,
                "applied_cents": advice.applied_cents,
                "unapplied_cents": advice.unapplied_cents,
                "lines": [
                    {
                        "number": line.number,
                        "invoice_total_cents": line.invoice_total_cents,
                        "applied_cents": line.applied_cents,
                        "still_owed_cents": line.still_owed_cents,
                    }
                    for line in advice.lines
                ],
            },
        )
    out.write(f"remittance for {money(advice.amount_cents)} ({advice.reference})\n")
    out.write(
        table(
            ("INVOICE", "TOTAL", "APPLIED", "STILL OWED"),
            [
                (
                    line.number,
                    money(line.invoice_total_cents),
                    money(line.applied_cents),
                    money(line.still_owed_cents),
                )
                for line in advice.lines
            ],
        )
        + "\n"
    )
    out.write(
        f"applied {money(advice.applied_cents)}, held on account {money(advice.unapplied_cents)}\n"
    )
    return int(ExitStatus.OK)
