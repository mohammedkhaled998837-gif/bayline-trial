"""The worklist: the calls one site makes today, in the order it makes them.

Each of the three things on it has a report of its own, and reading three reports to build one
morning is how a promise gets missed. The order is the product's: a promise the carrier did
not keep, then a dispute blocking a bill, then the bills that are simply late.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    money,
    repositories,
    table,
    write_json,
    write_new,
    write_page,
)
from bayline.domain.documents_ledger import render_worklist
from bayline.domain.worklist import (
    CHASE,
    DISPUTE,
    KINDS,
    OVER_LIMIT,
    PROMISE_PAST_ITS_DAY,
    WorkItem,
)
from bayline.services.worklist import worklist_by_site, worklist_for

_TITLES = {
    PROMISE_PAST_ITS_DAY: "Promises past their day",
    DISPUTE: "Disputes to answer",
    OVER_LIMIT: "Accounts past their limit",
    CHASE: "Bills that are late",
}


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report worklist``."""

    parser = actions.add_parser("worklist", help="the calls one site makes today, in order")
    parser.add_argument("--facility", default=None, dest="facility_id")
    parser.add_argument("--as-of", required=True, dest="as_of")
    parser.add_argument(
        "--all-sites",
        action="store_true",
        dest="all_sites",
        help="every site's calls in one list, named with the site",
    )
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument(
        "--kind",
        default=None,
        choices=KINDS,
        help="only this kind of call",
    )
    parser.add_argument("--out", default=None, help="write the list as a page")
    parser.add_argument("--export", default=None, dest="export_path", help="write the list as CSV")
    reports_shared.add_force(parser)
    parser.set_defaults(handler=worklist)


def worklist(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print what the site has to call about, in the order the calls are made."""

    as_of = local_instant(context, args.as_of)
    items = _items(context, args, as_of=as_of)
    if args.out is not None:
        if args.facility_id is None:
            raise ValidationError("give --facility for the page: it names one site")
        facility = repositories.facilities.get(context.database, args.facility_id)
        return int(
            write_page(
                out,
                render_worklist(items, facility=facility, as_of=as_of, titles=_TITLES),
                args.out,
                "wrote the worklist",
                force=getattr(args, "force", False),
            )
        )
    if args.export_path is not None:
        write_new(Path(args.export_path), _csv(items), force=getattr(args, "force", False))
        out.write(f"wrote the worklist to {args.export_path}\n")
        return int(ExitStatus.OK)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "site": item.site_code,
                    "kind": item.kind,
                    "carrier_id": item.carrier_id,
                    "subject": item.subject,
                    "days": item.days,
                    "amount_cents": item.amount_cents,
                    "note": item.note,
                }
                for item in items
            ],
        )
    if not items:
        out.write("nothing to call about today\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("SITE", "WHAT", "CARRIER", "SUBJECT", "DAYS", "AMOUNT", "NOTE"),
            [
                (
                    item.site_code,
                    item.kind,
                    reports_shared.carrier_code(context, item.carrier_id),
                    item.subject,
                    str(item.days),
                    money(item.amount_cents),
                    item.note,
                )
                for item in items
            ],
        )
        + "\n"
    )
    out.write(
        f"{len(items)} call(s), {money(sum(item.amount_cents for item in items))} on the list\n"
    )
    return int(ExitStatus.OK)


def _items(context: Context, args: argparse.Namespace, *, as_of: datetime) -> list[WorkItem]:
    """The calls asked for: one site or the group, narrowed to a carrier or a kind."""

    if args.all_sites:
        items = worklist_by_site(context.database, as_of=as_of)
    elif args.facility_id is None:
        raise ValidationError("give --facility, or --all-sites for every site")
    else:
        items = worklist_for(context.database, args.facility_id, as_of=as_of)
    if args.carrier_id is not None:
        items = [item for item in items if item.carrier_id == args.carrier_id]
    if args.kind is not None:
        items = [item for item in items if item.kind == args.kind]
    return items


def _csv(items: list[WorkItem]) -> str:
    """The list as rows, in the order the table prints them."""

    lines = ["site,kind,carrier_id,subject,days,amount_cents,note"]
    for item in items:
        lines.append(
            f"{item.site_code},{item.kind},{item.carrier_id},{item.subject},{item.days},"
            f"{item.amount_cents},{item.note}"
        )
    return "\n".join(lines) + "\n"
