"""Report commands: door utilisation, dwell, aging and detention totals."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
from typing import TextIO, TypeVar

from bayline.cli.commands import (
    reports_close,
    reports_collection,
    reports_credit,
    reports_credit_moves,
    reports_free_time,
    reports_money,
    reports_payloads,
    reports_promises,
    reports_shared,
    reports_worklist,
    reports_write_offs,
    reports_yard,
)
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    non_negative_int,
    repositories,
    validation_failure,
    write_json,
    write_new,
    write_page,
)
from bayline.cli.commands.reports_shared import (
    add_window,
    render_rows,
)
from bayline.domain.documents import render_scorecard
from bayline.domain.notice_pages import render_digest
from bayline.services.digest import weekly_digest
from bayline.services.exchange_export_cuts import (
    export_scorecard,
    export_scorecard_months,
)
from bayline.services.reports_carriers import (
    scorecard_months_report,
    scorecard_report,
)

R = TypeVar("R")


def _register_scorecard(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the scorecard, the one report cut per carrier and per month."""

    scorecard = actions.add_parser("scorecard", help="booking outcomes and punctuality per carrier")
    add_window(scorecard)
    scorecard.add_argument(
        "--grace",
        type=non_negative_int,
        default=0,
        help="minutes after the booked start that still count as on time",
    )
    scorecard.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    scorecard.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut the scorecard by the calendar month each booking fell in",
    )
    scorecard.add_argument(
        "--export", default=None, dest="export_path", help="write the scorecard as CSV"
    )
    scorecard.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    scorecard.add_argument(
        "--out", default=None, help="write the scorecard as a page instead of a table"
    )
    scorecard.set_defaults(handler=_scorecard)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``report`` command group."""

    group = subparsers.add_parser("report", help="read the operational numbers")
    actions = group.add_subparsers(dest="report_command", metavar="ACTION")

    reports_yard.register(actions)
    reports_close.register(actions)
    reports_money.register(actions)
    reports_collection.register(actions)
    reports_free_time.register(actions)
    reports_promises.register(actions)
    reports_credit.register(actions)
    reports_credit_moves.register(actions)
    reports_worklist.register(actions)
    reports_write_offs.register(actions)
    _register_scorecard(actions)

    digest = actions.add_parser("digest", help="the week in one page")
    digest.add_argument("--as-of", required=True, dest="as_of")
    digest.add_argument(
        "--days",
        type=non_negative_int,
        default=7,
        help="how far back the movement covers (default: 7)",
    )
    digest.add_argument("--out", default=None, help="write the page to a file instead of stdout")
    digest.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the page if it is already there",
    )
    digest.set_defaults(handler=_digest)


def _digest(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    as_of = local_instant(context, args.as_of)
    found = weekly_digest(context.database, as_of=as_of, days=args.days)
    if context.as_json:
        return write_json(out, reports_payloads.digest_payload(found))
    page = render_digest(found, as_of=as_of, zone=context.zone)
    if args.out is None:
        out.write(page)
        return int(ExitStatus.OK)
    target = Path(args.out)
    write_new(target, page, force=getattr(args, "force", False))
    target.chmod(0o600)
    out.write(f"wrote the digest to {target}\n")
    return int(ExitStatus.OK)


def _scorecard_by_month(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    start: datetime,
    end: datetime,
) -> int:
    reports_shared.one_output(args)
    if args.out is not None:
        raise validation_failure(
            "--by-month",
            "--out writes the page for one window; leave --by-month off or use --export",
        )
    rows = scorecard_months_report(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        grace_minutes=args.grace,
        carrier_id=args.carrier_id,
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_scorecard_months(rows),
            args.export_path,
            "wrote the scorecard",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        lambda row: {
            "month_start": row[0].isoformat(),
            **reports_payloads.scorecard_payload(row[1]),
        },
        ("MONTH", "CARRIER", "BOOKED", "KEPT", "KEPT %", "CANCELLED", "NO-SHOW", "LATE"),
        cells=lambda row: (
            row[0].isoformat()[:7],
            reports_shared.carrier_code(context, row[1].carrier_id),
            str(row[1].booked),
            str(row[1].completed),
            reports_shared.percent_text(row[1].completion_basis_points),
            str(row[1].cancelled),
            str(row[1].no_shows),
            str(row[1].late_arrivals),
        ),
    )


def _scorecard(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    start = local_instant(context, args.start)
    end = local_instant(context, args.end)
    if args.by_month:
        return _scorecard_by_month(context, args, out, start=start, end=end)
    rows = scorecard_report(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        grace_minutes=args.grace,
        carrier_id=args.carrier_id,
    )
    if args.out is not None:
        page = render_scorecard(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            start=start,
            end=end,
            grace_minutes=args.grace,
        )
        return write_page(
            out, page, args.out, "wrote the scorecard", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_scorecard(rows),
            args.export_path,
            "wrote the scorecard",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.scorecard_payload,
        ("CARRIER", "BOOKED", "KEPT", "KEPT %", "CANCELLED", "NO-SHOW", "LATE", "AVG LATE MIN"),
        cells=lambda row: (
            reports_shared.carrier_code(context, row.carrier_id),
            str(row.booked),
            str(row.completed),
            reports_shared.percent_text(row.completion_basis_points),
            str(row.cancelled),
            str(row.no_shows),
            str(row.late_arrivals),
            f"{row.average_lateness_minutes:.1f}",
        ),
    )
