"""The month close: one site's month written into one folder.

Closing a month means the same four answers every time - what is still owed, whose money is
held, what was credited, what came in - and each of them already has a page. This command runs
them for one month and writes them together with a cover, so a site hands over a month instead
of remembering five commands.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    money,
    repositories,
    validation_failure,
    write_json,
)
from bayline.services.close import (
    close_all_sites,
    close_month,
    month_window,
    write_close_pack,
    write_portfolio_close,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the month close to the ``report`` group."""

    close = actions.add_parser(
        "close", help="write a site's month close - aging, held, credits and a cover - to a folder"
    )
    close.add_argument("--facility", default=None, dest="facility_id")
    close.add_argument(
        "--all-sites",
        action="store_true",
        dest="all_sites",
        help="close every site into its own folder, with a cover comparing them",
    )
    close.add_argument("--month", required=True, help="the month to close, as YYYY-MM")
    close.add_argument(
        "--out", required=True, dest="out_dir", type=Path, help="the folder the close is written to"
    )
    close.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    close.add_argument(
        "--export",
        action="store_true",
        dest="spreadsheets",
        help="also write the aging, held and billing figures as CSV beside the pages",
    )
    close.set_defaults(handler=_close)


def _close_every_site(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Close the month for every site, one folder each, with a cover comparing them."""

    sites = repositories.facilities.list_all(context.database)
    if not sites:
        raise validation_failure("facility", "there is no site to close")
    try:
        window = month_window(args.month, sites[0].timezone)
    except ValueError as error:
        raise validation_failure("month", str(error)) from error
    closes = close_all_sites(context.database, window=window)
    written = write_portfolio_close(context.database, closes, args.out_dir, zone=sites[0].timezone)
    if context.as_json:
        return write_json(
            out,
            {
                "month": window.label,
                "sites": [
                    {
                        "facility_id": close.pack.facility.id,
                        "code": close.folder,
                        "outstanding_cents": close.pack.outstanding_cents,
                        "held_cents": close.pack.held_cents,
                        "credited_cents": close.pack.credited_cents,
                        "received_cents": close.pack.received_cents,
                    }
                    for close in closes
                ],
                "files": [str(path) for path in written],
            },
        )
    out.write(
        f"closed {window.label} for {len(closes)} site(s): {len(written)} files in {args.out_dir}\n"
    )
    out.write(
        f"still owed {money(sum(close.pack.outstanding_cents for close in closes))}, "
        f"held {money(sum(close.pack.held_cents for close in closes))}, "
        f"received {money(sum(close.pack.received_cents for close in closes))}\n"
    )
    return int(ExitStatus.OK)


def _close(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if (args.facility_id is None) == (not args.all_sites):
        raise validation_failure("facility", "give --facility or --all-sites")
    if args.all_sites:
        return _close_every_site(context, args, out)
    facility = repositories.facilities.get(context.database, args.facility_id)
    try:
        window = month_window(args.month, facility.timezone)
    except ValueError as error:
        raise validation_failure("month", str(error)) from error
    pack = close_month(context.database, args.facility_id, window=window)
    written = write_close_pack(
        context.database,
        pack,
        args.out_dir,
        zone=facility.timezone,
        spreadsheets=args.spreadsheets,
    )
    if context.as_json:
        return write_json(
            out,
            {
                "facility_id": pack.facility.id,
                "month": pack.window.label,
                "outstanding_cents": pack.outstanding_cents,
                "held_cents": pack.held_cents,
                "credited_cents": pack.credited_cents,
                "received_cents": pack.received_cents,
                "written_off_cents": pack.written_off_cents,
                "promised_cents": pack.promised_cents,
                "files": [str(path) for path in written],
            },
        )
    out.write(
        f"closed {pack.window.label} for {pack.facility.code}: "
        f"{len(written)} files in {args.out_dir}\n"
    )
    out.write(
        f"still owed {money(pack.outstanding_cents)}, held {money(pack.held_cents)}, "
        f"credited {money(pack.credited_cents)}, received {money(pack.received_cents)}\n"
    )
    return int(ExitStatus.OK)
