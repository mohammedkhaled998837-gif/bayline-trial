"""`contract quote`: what a hypothetical visit would cost under one contract.

The quoting command prices a dwell that has not happened, which is a different
question from the commands that read or change a contract, so it lives here with the
three small formatters only it uses.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, money, non_negative_int, table
from bayline.cli.render import detail_page, dump
from bayline.services.contracts import quote_detention


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the quoting command to the ``contract`` group."""

    quote = actions.add_parser("quote", help="price a hypothetical visit under a contract")
    quote.add_argument("--id", required=True, dest="contract_id")
    quote.add_argument(
        "--dwell-minutes", required=True, type=non_negative_int, dest="dwell_minutes"
    )
    quote.set_defaults(handler=_quote)


def _quote(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    contract, breakdown = quote_detention(
        context.database, args.contract_id, dwell_minutes=args.dwell_minutes
    )
    if context.as_json:
        out.write(
            dump(
                {
                    "contract_id": contract.id,
                    "code": contract.code,
                    "dwell_minutes": breakdown.dwell_minutes,
                    "free_minutes": breakdown.free_minutes,
                    "billable_minutes": breakdown.billable_minutes,
                    "capped": breakdown.capped,
                    "total_cents": breakdown.total_cents,
                    "lines": [
                        {
                            "starts_after_minutes": line.starts_after_minutes,
                            "ends_after_minutes": line.ends_after_minutes,
                            "minutes": line.minutes,
                            "increments": line.increments,
                            "rate_cents": line.rate_cents,
                            "amount_cents": line.amount_cents,
                        }
                        for line in breakdown.lines
                    ],
                }
            )
            + "\n"
        )
        return int(ExitStatus.OK)
    lines = detail_page(
        f"quote for contract {contract.code} ({contract.id})",
        [
            ("dwell", _hours(breakdown.dwell_minutes)),
            ("free", _hours(breakdown.free_minutes)),
            ("billable", _hours(breakdown.billable_minutes)),
        ],
    )
    if breakdown.lines:
        lines.append("")
        lines.append(
            table(
                ("AFTER (MIN)", "MINUTES", "INCREMENTS", "RATE", "AMOUNT"),
                [
                    (
                        str(line.starts_after_minutes),
                        str(line.minutes),
                        str(line.increments),
                        money(line.rate_cents),
                        money(line.amount_cents),
                    )
                    for line in breakdown.lines
                ],
            )
        )
    cap = "" if not breakdown.capped else " (capped)"
    lines.append(f"total {money(breakdown.total_cents)}{cap}")
    out.write("\n".join(lines) + "\n")
    return int(ExitStatus.OK)


def _hours(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    return f"{hours}h{remainder:02d} ({minutes} minutes)"
