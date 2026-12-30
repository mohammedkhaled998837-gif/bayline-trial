"""The promise report: the days carriers named, and how many of them held.

A promise is the cheapest kind of collection work there is - the site waited instead of
chasing - so the report says what the waiting was worth: how many promises came in, how many
were kept, and how much money the kept ones carried.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
from typing import TextIO

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_calendar_day,
    money,
    table,
    write_json,
    write_new,
)
from bayline.domain.promises import Promise
from bayline.services.reports_promises import (
    past_their_day,
    past_their_day_by_site,
    promise_months_report,
    promise_report,
    promise_rows,
    promises_by_site,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach ``report promises``."""

    parser = actions.add_parser("promises", help="what carriers promised, and how much held")
    parser.add_argument("--facility", default=None, dest="facility_id")
    parser.add_argument("--start", default=None, help="the window's first day")
    parser.add_argument("--end", default=None, help="the day after the window's last day")
    parser.add_argument(
        "--all-sites",
        action="store_true",
        dest="all_sites",
        help="one row per site, and the group's total, instead of one site",
    )
    parser.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    parser.add_argument(
        "--past-due",
        action="store_true",
        dest="past_due",
        help="the promises whose day has passed and nobody has closed",
    )
    parser.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut the promises by the month they were promised for",
    )
    parser.add_argument(
        "--export", default=None, dest="export_path", help="write the promises as CSV"
    )
    reports_shared.add_force(parser)
    parser.set_defaults(handler=promises)


def promises(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Print what the carriers promised in the window."""

    if args.past_due:
        if args.all_sites:
            return _past_due_sites(context, out)
        if args.facility_id is None:
            raise ValidationError("give --facility, or --all-sites for every site")
        return _past_due(context, args, out)
    if args.start is None or args.end is None:
        raise ValidationError("give --start and --end for the window, or --past-due")
    start = _day(context, args.start)
    end = _day(context, args.end)
    if args.all_sites:
        return _sites(context, args, out, start=start, end=end)
    if args.export_path is not None:
        return _export(context, args, out, start=start, end=end)
    if args.by_month:
        return _by_month(context, args, out, start=start, end=end)
    return _table(context, args, out, start=start, end=end)


def _export(
    context: Context, args: argparse.Namespace, out: TextIO, *, start: date, end: date
) -> int:
    """Write the rows behind the figures, and say where they went."""

    write_new(
        Path(args.export_path),
        _csv(
            promise_rows(
                context.database,
                args.facility_id,
                start=start,
                end=end,
                carrier_id=args.carrier_id,
            )
        ),
        force=getattr(args, "force", False),
    )
    out.write(f"wrote the promises to {args.export_path}\n")
    return int(ExitStatus.OK)


def _table(
    context: Context, args: argparse.Namespace, out: TextIO, *, start: date, end: date
) -> int:
    """The promises per carrier, by how they ended."""

    rows = promise_report(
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
                    "carrier_id": row.carrier_id,
                    "promises": row.promises,
                    "kept": row.kept,
                    "broken": row.broken,
                    "open": row.open,
                    "promised_cents": row.promised_cents,
                    "kept_cents": row.kept_cents,
                    "kept_late_days": row.kept_late_days,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no carrier promised anything in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            (
                "CARRIER",
                "PROMISES",
                "KEPT",
                "BROKEN",
                "OPEN",
                "PROMISED",
                "KEPT MONEY",
                "LATE BY",
            ),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    str(row.promises),
                    str(row.kept),
                    str(row.broken),
                    str(row.open),
                    money(row.promised_cents),
                    money(row.kept_cents),
                    _late(row.kept_late_days),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(
        f"{sum(row.promises for row in rows)} promises, "
        f"{sum(row.kept for row in rows)} kept, "
        f"{money(sum(row.promised_cents for row in rows))} promised\n"
    )
    return int(ExitStatus.OK)


def _day(context: Context, text: str) -> date:
    """A window edge as the site's own calendar day."""

    return local_calendar_day(context, text)


def _csv(rows: list[Promise]) -> str:
    """The rows behind the figures, one line each."""

    lines = ["invoice_id,carrier_id,amount_cents,promised_for,state,note"]
    for row in rows:
        lines.append(
            f"{row.invoice_id},{row.carrier_id},{row.amount_cents},"
            f"{row.promised_for.isoformat()},{row.state},{row.note}"
        )
    return "\n".join(lines) + "\n"


def _by_month(
    context: Context, args: argparse.Namespace, out: TextIO, *, start: date, end: date
) -> int:
    """The months carriers promised money for, oldest first."""

    months = promise_months_report(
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
                    "promises": row.promises,
                    "kept": row.kept,
                    "broken": row.broken,
                    "open": row.open,
                    "promised_cents": row.promised_cents,
                }
                for row in months
            ],
        )
    if not months:
        out.write("no carrier promised anything in the window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "PROMISES", "KEPT", "BROKEN", "OPEN", "PROMISED"),
            [
                (
                    row.month_start.isoformat(),
                    str(row.promises),
                    str(row.kept),
                    str(row.broken),
                    str(row.open),
                    money(row.promised_cents),
                )
                for row in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _sites(
    context: Context, args: argparse.Namespace, out: TextIO, *, start: date, end: date
) -> int:
    """What each site was promised, and the group's total."""

    sites = promises_by_site(context.database, start=start, end=end)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "site": code,
                    "promises": count,
                    "kept": kept,
                    "promised_cents": cents,
                }
                for code, count, kept, cents in sites
            ],
        )
    if not sites:
        out.write("there is no site to report on\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("SITE", "PROMISES", "KEPT", "PROMISED"),
            [(code, str(count), str(kept), money(cents)) for code, count, kept, cents in sites],
        )
        + "\n"
    )
    out.write(
        f"{sum(count for _code, count, _kept, _cents in sites)} promises, "
        f"{money(sum(cents for _code, _count, _kept, cents in sites))} promised\n"
    )
    return int(ExitStatus.OK)


def _past_due(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The promises the carrier named and did not keep, soonest day first."""

    today = date.today()
    rows = past_their_day(
        context.database,
        args.facility_id,
        today=today,
        carrier_id=args.carrier_id,
    )
    if args.export_path is not None:
        write_new(
            Path(args.export_path),
            _late_csv(rows, today=today),
            force=getattr(args, "force", False),
        )
        out.write(f"wrote the promises past their day to {args.export_path}\n")
        return int(ExitStatus.OK)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "id": row.id,
                    "invoice_id": row.invoice_id,
                    "carrier_id": row.carrier_id,
                    "amount_cents": row.amount_cents,
                    "promised_for": row.promised_for.isoformat(),
                    "days_past": (today - row.promised_for).days,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("no promise is past its day\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "PROMISED FOR", "DAYS PAST", "AMOUNT", "INVOICE"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    row.promised_for.isoformat(),
                    str((today - row.promised_for).days),
                    money(row.amount_cents),
                    row.invoice_id,
                )
                for row in rows
            ],
        )
        + "\n"
    )
    out.write(
        f"{len(rows)} promise(s) past their day, "
        f"{money(sum(row.amount_cents for row in rows))} still waited on\n"
    )
    return int(ExitStatus.OK)


def _past_due_sites(context: Context, out: TextIO) -> int:
    """Each site's promises past their day, and the group's total."""

    rows = past_their_day_by_site(context.database, today=date.today())
    if context.as_json:
        return write_json(
            out,
            [
                {"site": code, "promises": count, "amount_cents": cents}
                for code, count, cents in rows
            ],
        )
    if not rows:
        out.write("there is no site to report on\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("SITE", "PROMISES PAST THEIR DAY", "STILL WAITED ON"),
            [(code, str(count), money(cents)) for code, count, cents in rows],
        )
        + "\n"
    )
    out.write(
        f"{sum(count for _code, count, _cents in rows)} promise(s) past their day, "
        f"{money(sum(cents for _code, _count, cents in rows))} still waited on\n"
    )
    return int(ExitStatus.OK)


def _late(days: float | None) -> str:
    """How late a carrier is, on average, on the promises it keeps."""

    if days is None:
        return "-"
    if days < 0:
        return f"{-days:.1f}d early"
    return f"{days:.1f}d"


def _late_csv(rows: list[Promise], *, today: date) -> str:
    """The morning list as CSV, one row per promise, soonest day first."""

    lines = ["invoice_id,carrier_id,amount_cents,promised_for,days_past"]
    for row in rows:
        lines.append(
            f"{row.invoice_id},{row.carrier_id},{row.amount_cents},"
            f"{row.promised_for.isoformat()},{(today - row.promised_for).days}"
        )
    return "\n".join(lines) + "\n"
