"""The credit-limits report: what each account may owe, and how close it is.

The aging report says how old the money is; this says how much of it the site agreed to carry
in the first place. A carrier that is past its limit is the row that starts the conversation,
so those come first whether or not anything is late.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    money,
    table,
    write_json,
    write_new,
)
from bayline.domain.reports_credit import CarrierCredit
from bayline.services.reports_credit import credit_report


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report credit-limits``."""

    parser = actions.add_parser("credit-limits", help="what each carrier may owe, and what it owes")
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument(
        "--over-only",
        action="store_true",
        dest="over_only",
        help="only the accounts already past their limit",
    )
    parser.add_argument(
        "--as-of",
        default=None,
        dest="as_of",
        help="read the ceiling against the balance the account carried at that moment",
    )
    parser.add_argument("--export", default=None, dest="export_path", help="write the rows as CSV")
    reports_shared.add_force(parser)
    parser.set_defaults(handler=credit)


def credit(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print each carrier's limit, balance and room."""

    as_of = local_instant(context, args.as_of) if args.as_of else None
    rows = credit_report(context.database, carrier_id=args.carrier_id, as_of=as_of)
    if args.over_only:
        rows = [row for row in rows if row.over]
    if args.export_path is not None:
        write_new(Path(args.export_path), _csv(rows), force=getattr(args, "force", False))
        out.write(f"wrote the credit reading to {args.export_path}\n")
        return int(ExitStatus.OK)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": row.carrier_id,
                    "code": row.code,
                    "credit_limit_cents": row.limit_cents,
                    "outstanding_cents": row.outstanding_cents,
                    "room_cents": row.room_cents,
                    "over": row.over,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no carrier has a limit or owes anything\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "LIMIT", "OWED", "ROOM", "STATE"),
            [
                (
                    row.code,
                    "-" if not row.limit_cents else money(row.limit_cents),
                    money(row.outstanding_cents),
                    "-" if row.room_cents is None else money(row.room_cents),
                    "over" if row.over else ("limited" if row.limit_cents else "no limit"),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(
        f"{len(rows)} account(s), "
        f"{money(sum(row.outstanding_cents for row in rows))} owed in total\n"
    )
    return int(ExitStatus.OK)


def _csv(rows: list[CarrierCredit]) -> str:
    """The rows behind the table, one line each."""

    lines = ["code,credit_limit_cents,outstanding_cents,room_cents,over"]
    for row in rows:
        room = "" if row.room_cents is None else str(row.room_cents)
        lines.append(
            f"{row.code},{row.limit_cents},{row.outstanding_cents},{room},"
            f"{'yes' if row.over else 'no'}"
        )
    return "\n".join(lines) + "\n"
