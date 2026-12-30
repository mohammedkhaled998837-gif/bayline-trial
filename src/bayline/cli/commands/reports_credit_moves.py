"""The credit-moves report: whose ceiling the site changed, and which way.

The credit report says what every account may owe today. This says what the site decided
about those ceilings in a window, so a credit review reads the decisions rather than working
them out from the balances they left behind.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    day_text,
    local_instant,
    money,
    table,
    write_json,
    write_new,
)
from bayline.domain.reports_credit_moves import CreditMoveRow, tightened_count
from bayline.services.reports_credit_moves import credit_moves


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report credit-moves``."""

    parser = actions.add_parser("credit-moves", help="the ceiling decisions taken in a window")
    parser.add_argument("--start", required=True, help="first day of the window")
    parser.add_argument("--end", required=True, help="the day after the window ends")
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument("--export", default=None, dest="export_path", help="write the rows as CSV")
    reports_shared.add_force(parser)
    parser.set_defaults(handler=moves)


def moves(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print every ceiling decision taken in the window, newest first."""

    start = local_instant(context, args.start)
    end = local_instant(context, args.end)
    rows = credit_moves(context.database, start=start, end=end, carrier_id=args.carrier_id)
    if args.export_path is not None:
        write_new(Path(args.export_path), _csv(rows), force=getattr(args, "force", False))
        out.write(f"wrote the credit moves to {args.export_path}\n")
        return int(ExitStatus.OK)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": row.carrier_id,
                    "code": row.code,
                    "direction": row.direction,
                    "previous_cents": row.previous_cents,
                    "new_cents": row.new_cents,
                    "delta_cents": row.delta_cents,
                    "owed_cents": row.owed_cents,
                    "already_over": row.already_over,
                    "changed_at": row.changed_at.isoformat(),
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no credit limit was changed in this window\n")
        return int(ExitStatus.OK)
    out.write(_page(rows, context.zone) + "\n")
    out.write(f"{len(rows)} move(s), {tightened_count(rows)} of them tightened an account\n")
    return int(ExitStatus.OK)


def _page(rows: list[CreditMoveRow], zone: str) -> str:
    """The rows as the table the office reads."""

    return table(
        ("CHANGED", "CARRIER", "MOVE", "FROM", "TO", "DELTA", "OWED THEN"),
        [
            (
                day_text(row.changed_at, zone),
                row.code,
                row.direction,
                _limit(row.previous_cents),
                _limit(row.new_cents),
                _delta(row.delta_cents),
                _owed(row),
            )
            for row in rows
        ],
    )


def _limit(cents: int) -> str:
    """A ceiling as the report reads it, where zero means there was none to report."""

    return "none" if cents == 0 else money(cents)


def _delta(cents: int) -> str:
    """The move in money, signed, because the direction reads off the number."""

    if cents == 0:
        return "-"
    return f"+{money(cents)}" if cents > 0 else f"-{money(-cents)}"


def _owed(row: CreditMoveRow) -> str:
    """What the account owed when the decision was taken, marked when it was already over."""

    if row.owed_cents is None:
        return "-"
    return f"{money(row.owed_cents)} over" if row.already_over else money(row.owed_cents)


def _csv(rows: list[CreditMoveRow]) -> str:
    """The rows behind the table, one line each."""

    lines = ["changed_at,code,direction,previous_cents,new_cents,delta_cents,owed_cents"]
    for row in rows:
        lines.append(
            f"{row.changed_at.isoformat()},{row.code},{row.direction},"
            f"{row.previous_cents},{row.new_cents},{row.delta_cents},"
            f"{'' if row.owed_cents is None else row.owed_cents}"
        )
    return "\n".join(lines) + "\n"
