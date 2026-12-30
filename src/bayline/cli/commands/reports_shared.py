"""The parts every report module shares: the window options and the two ways to answer.

Reports are split by what they are about, but they all ask for the same window and
they all answer either as JSON or as a table. That pair lives here so the split
modules do not each grow their own copy.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import datetime
from typing import TextIO, TypeVar

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    repositories,
    table,
    write_json,
)
from bayline.domain.portfolio import FacilityPosition

R = TypeVar("R")


def percent_text(basis_points: int) -> str:
    """Render basis points as a percentage with one decimal, resolved half-up.

    Integer arithmetic only: a report shown as a table and the same figure
    exported as JSON have to agree to the last digit, and a float format would
    leave that to whichever way the platform rounds.
    """

    tenths = (basis_points + 5) // 10
    return f"{tenths // 10}.{tenths % 10}%"


def render_rows(
    context: Context,
    out: TextIO,
    rows: list[R],
    payload: Callable[[R], dict[str, object]],
    headers: tuple[str, ...],
    cells: Callable[[R], tuple[str, ...]],
) -> int:
    """Write a report as JSON for scripts or as a table for people."""

    if context.as_json:
        return write_json(out, [payload(row) for row in rows])
    out.write(table(headers, [cells(row) for row in rows]) + "\n")
    return int(ExitStatus.OK)


def window(context: Context, args: argparse.Namespace) -> dict[str, datetime]:
    """The start and end a report was asked for, read in the operator's zone."""

    return {
        "start": local_instant(context, args.start),
        "end": local_instant(context, args.end),
    }


def add_force(parser: argparse.ArgumentParser) -> None:
    """The flag that lets a command replace a file it was pointed at.

    Every report and export writes where the operator says; refusing a file that is already
    there is what keeps a last month's copy from being replaced, and this is the flag that
    says the replacement was meant.
    """

    parser.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )


def one_output(args: argparse.Namespace) -> None:
    """Refuse asking for a page and a CSV in the same breath.

    Both flags write a file, and a command that took both used to write one and quietly
    ignore the other. The rule is here rather than at each command, so every report that
    grows a second output answers the same way.
    """

    if getattr(args, "out", None) is not None and getattr(args, "export_path", None) is not None:
        raise ValidationError("give --out or --export, not both")


def one_cut(args: argparse.Namespace, *flags: str) -> None:
    """Refuse two cuts of the same report at once.

    Every report that can be cut by carrier, month or quarter asks the same question of the
    parser: at most one of them was given. The check and the sentence live here so a new cut
    cannot arrive with its own wording, and so no report forgets to check at all.
    """

    given = [flag for flag in flags if getattr(args, flag.lstrip("-").replace("-", "_"), False)]
    if len(given) > 1:
        raise ValidationError(f"give {' or '.join(given)}, not both")


def add_window(parser: argparse.ArgumentParser) -> None:
    """The three options a report over a period always takes."""

    parser.add_argument("--facility", required=True, dest="facility_id")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)


def carrier_code(context: Context, carrier_id: str) -> str:
    """The short code a person recognises, for a table that would otherwise print an id.

    JSON keeps the id, because that is what a script joins on. The tables are read
    by people, and an operator knows ACME, not car_01KJ...
    """

    return repositories.carriers.get(context.database, carrier_id).code


def portfolio_payload(row: FacilityPosition) -> dict[str, object]:
    """One site's position as JSON; the portfolio table and the digest both use it."""

    return {
        "facility_id": row.facility.id,
        "code": row.facility.code,
        "open_invoices": row.open_invoices,
        "outstanding_cents": row.outstanding_cents,
        "overdue_cents": row.overdue_cents,
        "oldest_days_late": row.oldest_days_late,
        "disputes_open": row.disputes_open,
        "trailers_on_site": row.trailers_on_site,
    }
