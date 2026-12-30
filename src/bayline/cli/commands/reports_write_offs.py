"""The write-off report: what the site decided not to chase, and who it was.

A month that looks healthy can hide a debt the site quietly gave up on, so the figure is
printed beside the accounts it came from and the reasons are on the rows behind it.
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
    local_instant,
    money,
    table,
    write_json,
    write_new,
)
from bayline.domain.write_offs import WriteOff
from bayline.services.reports_write_offs import (
    write_off_months_report,
    write_off_report,
    write_off_rows,
    write_offs_by_site,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report write-offs``."""

    parser = actions.add_parser("write-offs", help="money the site stopped carrying, per carrier")
    parser.add_argument("--facility", default=None, dest="facility_id")
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument(
        "--all-sites",
        action="store_true",
        dest="all_sites",
        help="one row per site, and the group's total, instead of one site",
    )
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut the write-offs by the month the decision was taken in",
    )
    parser.add_argument(
        "--export", default=None, dest="export_path", help="write the write-offs as CSV"
    )
    reports_shared.add_force(parser)
    parser.set_defaults(handler=write_offs)


def write_offs(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print what the site wrote off in the window."""

    start = local_instant(context, args.start)
    end = local_instant(context, args.end)
    if args.all_sites:
        return _sites(context, args, out, start=start, end=end)
    rows = write_off_report(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        carrier_id=args.carrier_id,
    )
    if args.export_path is not None:
        write_new(
            Path(args.export_path),
            _csv(
                write_off_rows(
                    context.database,
                    args.facility_id,
                    start=start,
                    end=end,
                    carrier_id=args.carrier_id,
                )
            ),
            force=getattr(args, "force", False),
        )
        out.write(f"wrote the write-offs to {args.export_path}\n")
        return int(ExitStatus.OK)
    if args.by_month:
        return _by_month(context, args, out, start=start, end=end)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": row.carrier_id,
                    "write_offs": row.write_offs,
                    "amount_cents": row.amount_cents,
                    "oldest": row.oldest.isoformat(),
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("nothing was written off in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "WRITE-OFFS", "WRITTEN OFF", "OLDEST"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    str(row.write_offs),
                    money(row.amount_cents),
                    row.oldest.date().isoformat(),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(
        f"{sum(row.write_offs for row in rows)} write-offs, "
        f"{money(sum(row.amount_cents for row in rows))} given up on\n"
    )
    return int(ExitStatus.OK)


def _csv(rows: list[WriteOff]) -> str:
    """The rows behind the figures, one line each."""

    lines = ["invoice_id,carrier_id,amount_cents,reason,written_at"]
    for row in rows:
        lines.append(
            f"{row.invoice_id},{row.carrier_id},{row.amount_cents},{row.reason},"
            f"{row.written_at.isoformat()}"
        )
    return "\n".join(lines) + "\n"


def _by_month(
    context: Context, args: argparse.Namespace, out: TextIO, *, start: datetime, end: datetime
) -> int:
    """The months the site gave up on money, oldest first."""

    months = write_off_months_report(
        context.database,
        args.facility_id,
        start=start,
        end=end,
        carrier_id=args.carrier_id,
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": row.month_start.isoformat(),
                    "write_offs": row.write_offs,
                    "amount_cents": row.amount_cents,
                }
                for row in months
            ],
        )
    if not months:
        out.write("nothing was written off in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "WRITE-OFFS", "WRITTEN OFF"),
            [
                (row.month_start.isoformat(), str(row.write_offs), money(row.amount_cents))
                for row in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _sites(
    context: Context, args: argparse.Namespace, out: TextIO, *, start: datetime, end: datetime
) -> int:
    """What each site gave up on, and the group's total."""

    sites = write_offs_by_site(context.database, start=start, end=end)
    if context.as_json:
        return write_json(
            out,
            [
                {"site": code, "write_offs": count, "amount_cents": cents}
                for code, count, cents in sites
            ],
        )
    if not sites:
        out.write("there is no site to report on\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("SITE", "WRITE-OFFS", "WRITTEN OFF"),
            [(code, str(count), money(cents)) for code, count, cents in sites],
        )
        + "\n"
    )
    out.write(
        f"{sum(count for _code, count, _cents in sites)} write-offs, "
        f"{money(sum(cents for _code, _count, cents in sites))} given up on\n"
    )
    return int(ExitStatus.OK)
