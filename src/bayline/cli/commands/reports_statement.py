"""The statement command: one carrier's account, whole or cut into weeks and months."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    moment,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import window
from bayline.cli.render import dump
from bayline.domain.documents import render_statement
from bayline.domain.statements import (
    Statement,
)
from bayline.domain.statements_periods import (
    StatementMonth,
    StatementWeek,
)
from bayline.services.exchange_export_statement import (
    export_statement,
    export_statement_cut,
)
from bayline.services.statements import (
    carrier_statement,
    carrier_statement_months,
    carrier_statement_quarters,
    carrier_statement_weeks,
)


def movements(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Write the statement's movements as the CSV `export statement` writes for the window."""

    return write_page(
        out,
        export_statement(
            context.database,
            args.carrier_id,
            start=local_instant(context, args.start),
            end=local_instant(context, args.end),
        ),
        args.export_path,
        "wrote the statement",
        force=getattr(args, "force", False),
    )


def cut(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """One carrier's statement cut into weeks or months, as a table or as JSON."""

    start, end = local_instant(context, args.start), local_instant(context, args.end)
    cuts = [args.by_month, args.by_week, args.by_quarter]
    if sum(1 for cut in cuts if cut) > 1:
        raise ValidationError("give one of --by-week, --by-month or --by-quarter, not both")
    rows: list[StatementWeek] | list[StatementMonth]
    if args.by_quarter:
        rows = carrier_statement_quarters(context.database, args.carrier_id, start=start, end=end)
        heading = "QUARTER"
    elif args.by_month:
        rows = carrier_statement_months(context.database, args.carrier_id, start=start, end=end)
        heading = "MONTH"
    else:
        rows = carrier_statement_weeks(context.database, args.carrier_id, start=start, end=end)
        heading = "WEEK OF"
    if args.export_path is not None:
        return write_page(
            out,
            export_statement_cut(rows),
            args.export_path,
            "wrote the statement",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "period_start": row.period_start.isoformat(),
                    "opening_balance_cents": row.opening_balance_cents,
                    "billed_cents": row.billed_cents,
                    "credited_cents": row.credited_cents,
                    "paid_cents": row.paid_cents,
                    "refunded_cents": row.refunded_cents,
                    "net_cents": row.net_cents,
                    "closing_balance_cents": row.closing_balance_cents,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("nothing moved on this account in the period\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            (heading, "BILLED", "CREDITED", "PAID", "REFUNDED", "NET", "BALANCE"),
            [
                (
                    row.period_start.isoformat(),
                    money(row.billed_cents),
                    money(row.credited_cents),
                    money(row.paid_cents),
                    money(row.refunded_cents),
                    money(row.net_cents),
                    money(row.closing_balance_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(f"balance at the end {money(rows[-1].closing_balance_cents)}\n")
    return int(ExitStatus.OK)


def _account_payload(account: Statement) -> dict[str, object]:
    """The statement as the JSON an operator can pipe."""

    return {
        "carrier_id": account.carrier_id,
        "opening_balance_cents": account.opening_balance_cents,
        "closing_balance_cents": account.closing_balance_cents,
        "on_account_cents": account.on_account_cents,
        "memos": [
            {
                "occurred_at": memo.occurred_at.isoformat(),
                "reference": memo.reference,
                "amount_cents": memo.amount_cents,
            }
            for memo in account.memos
        ],
        "lines": [
            {
                "occurred_at": line.occurred_at.isoformat(),
                "kind": line.kind,
                "reference": line.reference,
                "invoice_id": line.invoice_id,
                "amount_cents": line.amount_cents,
                "balance_cents": line.balance_cents,
            }
            for line in account.lines
        ],
    }


def statement(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """One carrier's account: a table, a page to send, JSON or a CSV of the movements."""
    reports_shared.one_output(args)

    if args.by_week or args.by_month or args.by_quarter:
        return cut(context, args, out)
    account = carrier_statement(context.database, args.carrier_id, **window(context, args))
    if args.export_path is not None:
        return movements(context, args, out)
    if context.as_json:
        out.write(dump(_account_payload(account)))
        return int(ExitStatus.OK)
    if args.out is not None:
        period = window(context, args)
        page = render_statement(
            account,
            carrier=repositories.carriers.get(context.database, account.carrier_id),
            zone=context.zone,
            start=period["start"],
            end=period["end"],
        )
        return write_page(
            out, page, args.out, "wrote the statement", force=getattr(args, "force", False)
        )
    rows = [
        (
            moment(line.occurred_at, context.zone),
            line.kind,
            line.reference,
            money(line.amount_cents),
            money(line.balance_cents),
        )
        for line in account.lines
    ]
    out.write(table(("WHEN", "KIND", "REFERENCE", "AMOUNT", "BALANCE"), rows) + "\n")
    out.write(f"opening {money(account.opening_balance_cents)}\n")
    out.write(f"closing {money(account.closing_balance_cents)}\n")
    if account.memos:
        # Money that arrived with no invoice behind it: on the page so the carrier can
        # find its cheque, and outside the balance because nothing was charged with it.
        out.write(
            table(
                ("RECEIVED, NOT AGAINST AN INVOICE", "AMOUNT"),
                [
                    (
                        f"{moment(memo.occurred_at, context.zone)} {memo.reference}",
                        money(memo.amount_cents),
                    )
                    for memo in account.memos
                ],
            )
            + "\n"
        )
    if account.on_account_cents:
        out.write(f"money on account {money(account.on_account_cents)}\n")
    return int(ExitStatus.OK)
