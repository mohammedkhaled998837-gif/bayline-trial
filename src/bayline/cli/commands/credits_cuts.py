"""The credit list cut two ways: per carrier and per month."""

from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta
from typing import TextIO, TypedDict
from zoneinfo import ZoneInfo

from bayline.cli.commands import reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.parsing import local_day
from bayline.domain.documents_position_rollups import (
    render_credit_carriers,
    render_credit_months,
)
from bayline.services.credits_reports import (
    credits_by_carrier,
    credits_by_month,
)
from bayline.services.exchange_export_rollups import (
    export_credits_by_carrier,
    export_credits_by_month,
)


def list_by_carrier(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The credit list rolled up per carrier."""
    reports_shared.one_output(args)
    if args.export_path is not None:
        return write_page(
            out,
            export_credits_by_carrier(
                context.database,
                args.facility_id,
                **window_of(context, args),
            ),
            args.export_path,
            "wrote the credit roll-up",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        return write_page(
            out,
            render_credit_carriers(
                credits_by_carrier(
                    context.database,
                    args.facility_id,
                    **window_of(context, args),
                ),
                facility=repositories.facilities.get(context.database, args.facility_id),
                title=list_title(context, args),
            ),
            args.out,
            "wrote the credit roll-up",
            force=getattr(args, "force", False),
        )
    carriers = credits_by_carrier(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        raised_after=end_of_day(context, args.raised_after) if args.raised_after else None,
        raised_before=(end_of_day(context, args.raised_before) if args.raised_before else None),
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": carrier.carrier_id,
                    "name": carrier.name,
                    "notes": carrier.notes,
                    "credited_cents": carrier.credited_cents,
                    "tax_cents": carrier.tax_cents,
                    "net_cents": carrier.net_cents,
                    "reversed_notes": carrier.reversed_notes,
                    "reversed_cents": carrier.reversed_cents,
                }
                for carrier in carriers
            ],
        )
    if not carriers:
        out.write("no credit note was raised in this window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "NOTES", "CREDITED", "TAX", "NET", "TAKEN BACK"),
            [
                (
                    carrier.name,
                    str(carrier.notes),
                    money(carrier.credited_cents),
                    money(carrier.tax_cents),
                    money(carrier.net_cents),
                    f"{carrier.reversed_notes} / {money(carrier.reversed_cents)}",
                )
                for carrier in carriers
            ],
        )
        + "\n"
    )
    out.write(
        f"credited in the window {money(sum(carrier.credited_cents for carrier in carriers))}, "
        f"taken back {money(sum(carrier.reversed_cents for carrier in carriers))}\n"
    )
    return int(ExitStatus.OK)


def list_by_month(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The credit list cut by the month each note was raised in."""
    reports_shared.one_output(args)
    if args.export_path is not None:
        return write_page(
            out,
            export_credits_by_month(
                context.database,
                args.facility_id,
                **window_of(context, args),
            ),
            args.export_path,
            "wrote the credit roll-up",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        return write_page(
            out,
            render_credit_months(
                credits_by_month(
                    context.database,
                    args.facility_id,
                    **window_of(context, args),
                ),
                facility=repositories.facilities.get(context.database, args.facility_id),
                title=list_title(context, args),
            ),
            args.out,
            "wrote the credit roll-up",
            force=getattr(args, "force", False),
        )
    months = credits_by_month(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        raised_after=end_of_day(context, args.raised_after) if args.raised_after else None,
        raised_before=(end_of_day(context, args.raised_before) if args.raised_before else None),
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": month.month_start.isoformat(),
                    "notes": month.notes,
                    "credited_cents": month.credited_cents,
                    "tax_cents": month.tax_cents,
                    "net_cents": month.net_cents,
                    "reversed_notes": month.reversed_notes,
                    "reversed_cents": month.reversed_cents,
                }
                for month in months
            ],
        )
    if not months:
        out.write("no credit note was raised in this window\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "NOTES", "CREDITED", "TAX", "NET", "TAKEN BACK"),
            [
                (
                    month.month_start.isoformat()[:7],
                    str(month.notes),
                    money(month.credited_cents),
                    money(month.tax_cents),
                    money(month.net_cents),
                    f"{month.reversed_notes} / {money(month.reversed_cents)}",
                )
                for month in months
            ],
        )
        + "\n"
    )
    out.write(
        f"credited in the window {money(sum(month.credited_cents for month in months))}, "
        f"taken back {money(sum(month.reversed_cents for month in months))}\n"
    )
    return int(ExitStatus.OK)


class _CreditFilters(TypedDict):
    """The filters the credit list and every cut of it take, spelled once."""

    carrier_id: str | None
    raised_after: datetime | None
    raised_before: datetime | None


def window_of(context: Context, args: argparse.Namespace) -> _CreditFilters:
    """The filters every cut of the credit list shares: one carrier, and a raised-on window.

    The two date filters are read as whole days in the site's own clock, so a note raised at
    any hour of the day named is inside the window. They are worked out in one place because
    the list, the two roll-ups, the sheet and the CSV all have to filter the same way.
    """

    return {
        "carrier_id": args.carrier_id,
        "raised_after": end_of_day(context, args.raised_after) if args.raised_after else None,
        "raised_before": (end_of_day(context, args.raised_before) if args.raised_before else None),
    }


def end_of_day(context: Context, text: str) -> datetime:
    """The last instant of the day an operator named, so a note raised on it counts."""

    day = local_day(text)
    start = datetime.combine(day, time.min, tzinfo=ZoneInfo(context.zone))
    return start + timedelta(days=1) - timedelta(microseconds=1)


def list_title(context: Context, args: argparse.Namespace) -> str:
    """What the note list was filtered to, said the way the sheet can print it."""

    parts: list[str] = []
    if args.carrier_id is not None:
        parts.append(repositories.carriers.get(context.database, args.carrier_id).name)
    if args.raised_after is not None:
        parts.append(f"raised on or after {args.raised_after}")
    if args.raised_before is not None:
        parts.append(f"raised on or before {args.raised_before}")
    return ", ".join(parts) if parts else "every credit note at this site"
