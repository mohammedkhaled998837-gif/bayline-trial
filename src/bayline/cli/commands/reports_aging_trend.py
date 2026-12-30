"""The aging trend: the same money, read month by month and quarter by quarter.

The two trend cuts read the one ageing calculation the service layer owns; they differ only in
how far back they group. They sit together here so the two periods cannot drift apart, while
the site-today and per-carrier screens stay in the aging command module.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    money,
    non_negative_int,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.domain.documents_position_rollups import render_aging_months
from bayline.domain.reports_money_aging import AgingMonth
from bayline.services.exchange_export_rollups import export_aging_months
from bayline.services.reports_aging import aging_months_report, aging_quarters_report


def months(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The age bands at each of the last few month ends: is the money getting older?"""
    reports_shared.one_output(args)

    as_of = local_instant(context, args.as_of)
    trend = aging_months_report(
        context.database,
        args.facility_id,
        as_of=as_of,
        months=non_negative_int(args.months),
        carrier_id=args.carrier_id,
    )
    if args.out is not None:
        page = render_aging_months(
            trend,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
        )
        return write_page(
            out, page, args.out, "wrote the aging trend", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_aging_months(trend),
            args.export_path,
            "wrote the aging trend",
            force=getattr(args, "force", False),
        )
    return _trend(
        context,
        out,
        trend,
        heading="MONTH END",
        key="month_end",
        exporter=export_aging_months,
        empty="nothing was outstanding at any month end in the window",
    )


def quarters(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The age bands at each of the last few quarter ends: the board's view of the money."""
    reports_shared.one_output(args)

    as_of = local_instant(context, args.as_of)
    trend = aging_quarters_report(
        context.database,
        args.facility_id,
        as_of=as_of,
        quarters=non_negative_int(args.quarters),
        carrier_id=args.carrier_id,
    )
    if args.out is not None:
        raise ValidationError("--by-quarter: the quarter trend is a table or CSV, not a page")
    if args.export_path is not None:
        return write_page(
            out,
            export_aging_months(trend),
            args.export_path,
            "wrote the aging trend",
            force=getattr(args, "force", False),
        )
    return _trend(
        context,
        out,
        trend,
        heading="QUARTER END",
        key="quarter_end",
        exporter=export_aging_months,
        empty="nothing was outstanding at any quarter end in the window",
    )


def _trend(
    context: Context,
    out: TextIO,
    rows: list[AgingMonth],
    *,
    heading: str,
    key: str,
    exporter: Callable[[list[AgingMonth]], str],
    empty: str,
) -> int:
    """Write an ageing trend the same way whether it is cut by month or by quarter."""

    if context.as_json:
        return write_json(
            out,
            [
                {
                    key: row.month_end.isoformat(),
                    "bands_cents": list(row.bands),
                    "total_cents": row.total_cents,
                    "oldest_cents": row.oldest_cents,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write(empty + "\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            (heading, "UNDER 30", "31-60", "61-90", "90+", "TOTAL"),
            [
                (
                    row.month_end.isoformat(),
                    money(row.bands[0]),
                    money(row.bands[1]),
                    money(row.bands[2]),
                    money(row.bands[3]),
                    money(row.total_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)
