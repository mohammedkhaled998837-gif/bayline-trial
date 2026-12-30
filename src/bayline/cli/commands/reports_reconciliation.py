"""The reconciliation reports: the cash a site took, and where it went.

Money in, money sent back, and the part of a receipt still waiting for an invoice. The two
commands here answer that question for one carrier and for a whole site, and they share the
per-carrier rows so the two cannot print a different net for the same week.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import add_window, window
from bayline.domain.documents import render_weeks
from bayline.domain.documents_ledger import render_reconciliation
from bayline.domain.reports_money import (
    CarrierReconciliation,
    WeekSlice,
)
from bayline.services.exchange_export_disputes import (
    export_reconciliation,
    export_week_cash,
)
from bayline.services.reports import facility_reconciliation
from bayline.services.reports_refunds import reconciliation_report


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the two reconciliation commands to the ``report`` group."""

    reconciliation = actions.add_parser(
        "reconciliation", help="one carrier's cash over a period, with what is still held"
    )
    add_window(reconciliation)
    reconciliation.add_argument(
        "--carrier", default=None, dest="carrier_id", help="only this carrier"
    )
    reconciliation.add_argument(
        "--export", default=None, dest="export_path", help="write the reconciliation as CSV"
    )
    reconciliation.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    reconciliation.add_argument(
        "--out", default=None, help="write the reconciliation as a page instead of a table"
    )
    reconciliation.set_defaults(handler=_reconciliation)

    facility_rec = actions.add_parser(
        "facility-reconciliation", help="one site's cash over a period, by carrier or by week"
    )
    add_window(facility_rec)
    facility_rec.add_argument("--carrier", default=None, dest="carrier_id")
    facility_rec.add_argument(
        "--by-week", action="store_true", dest="by_week", help="group the period into weeks"
    )
    facility_rec.add_argument(
        "--export", default=None, dest="export_path", help="write the cash as CSV"
    )
    facility_rec.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    facility_rec.add_argument(
        "--out", default=None, help="write the weekly view as a page instead of a table"
    )
    facility_rec.set_defaults(handler=_facility_reconciliation)


def _facility_reconciliation(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    rows = facility_reconciliation(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        by_week=args.by_week,
        **window(context, args),
    )
    if args.by_week:
        if args.export_path is not None:
            return write_page(
                out,
                export_week_cash(rows),  # type: ignore[arg-type]
                args.export_path,
                "wrote the weekly cash",
                force=getattr(args, "force", False),
            )
        if args.out is not None:
            page = render_weeks(
                rows,  # type: ignore[arg-type]
                facility=repositories.facilities.get(context.database, args.facility_id),
                start=local_instant(context, args.start),
                end=local_instant(context, args.end),
            )
            return write_page(
                out, page, args.out, "wrote the weekly cash", force=getattr(args, "force", False)
            )
        return _weeks(context, rows, out)  # type: ignore[arg-type]
    if args.export_path is not None:
        return write_page(
            out,
            export_reconciliation(rows),  # type: ignore[arg-type]
            args.export_path,
            "wrote the reconciliation",
            force=getattr(args, "force", False),
        )
    return _carrier_rows(context, rows, out)  # type: ignore[arg-type]


def _weeks(context: Context, rows: list[WeekSlice], out: TextIO) -> int:
    """Print the period a week at a time, with the net and what is still held."""

    if context.as_json:
        return write_json(
            out,
            [
                {
                    "week_start": row.week_start.isoformat(),
                    "receipts_cents": row.receipts_cents,
                    "refunds_cents": row.refunds_cents,
                    "net_cents": row.net_cents,
                    "held_cents": row.held_cents,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no cash moved in this period\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("WEEK OF", "IN", "OUT", "NET", "STILL HELD"),
            [
                (
                    row.week_start.isoformat(),
                    money(row.receipts_cents),
                    money(row.refunds_cents),
                    money(row.net_cents),
                    money(row.held_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(
        f"{len(rows)} week(s), net {money(sum(row.net_cents for row in rows))}, "
        f"still held {money(sum(row.held_cents for row in rows))}\n"
    )
    return int(ExitStatus.OK)


def _reconciliation(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    rows = reconciliation_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **window(context, args),
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_reconciliation(rows),
            args.export_path,
            "wrote the reconciliation",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_reconciliation(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=local_instant(context, args.start),
            end=local_instant(context, args.end),
        )
        return write_page(
            out, page, args.out, "wrote the reconciliation", force=getattr(args, "force", False)
        )
    return _carrier_rows(context, rows, out)


def _carrier_rows(context: Context, rows: list[CarrierReconciliation], out: TextIO) -> int:
    """Print one period per carrier: the shape both reconciliation commands share."""

    if context.as_json:
        return write_json(out, [_reconciliation_payload(row) for row in rows])
    if not rows:
        out.write("no cash moved in this period\n")
        return int(ExitStatus.OK)
    table_rows = [
        (
            reports_shared.carrier_code(context, row.carrier_id),
            money(row.receipts_cents),
            money(row.refunds_cents),
            money(row.net_cents),
            money(row.held_cents),
        )
        for row in rows
    ]
    out.write(table(("CARRIER", "RECEIPTS", "REFUNDS", "NET", "STILL HELD"), table_rows) + "\n")
    out.write(
        f"total net {money(sum(row.net_cents for row in rows))}, "
        f"still held {money(sum(row.held_cents for row in rows))}\n"
    )
    return int(ExitStatus.OK)


def _reconciliation_payload(row: CarrierReconciliation) -> dict[str, object]:
    """The JSON shape of one carrier's reconciliation."""

    return {
        "carrier_id": row.carrier_id,
        "receipts_cents": row.receipts_cents,
        "refunds_cents": row.refunds_cents,
        "net_cents": row.net_cents,
        "held_cents": row.held_cents,
    }
