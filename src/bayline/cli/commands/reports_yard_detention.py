"""The pages that read how long a trailer sat on the site.

Dwell, exposure and overstay all answer one question from three angles: what the yard time
cost, what is still accruing, and which trailers have run past their free window. They read
the same clock, so they live together.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_payloads, reports_shared
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    moment,
    money,
    repositories,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import render_rows, window
from bayline.domain.documents_position import render_exposure
from bayline.domain.reports_exposure import (
    ExposureRow,
    exposure_by_carrier,
)
from bayline.services.exchange_export_dwell import (
    export_dwell,
    export_dwell_months,
    export_exposure,
    export_exposure_by_carrier,
    export_overstay,
)
from bayline.services.reports_doors import dwell_months_report, dwell_report
from bayline.services.reports_exposure import exposure_report, overstay_report


def _dwell(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    if args.by_month:
        return _dwell_by_month(context, args, out)
    rows = dwell_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **window(context, args),
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_dwell(rows),
            args.export_path,
            "wrote dwell",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.dwell_payload,
        ("CARRIER", "VISITS", "AVG MIN", "LONGEST MIN", "OPEN"),
        cells=lambda row: (
            reports_shared.carrier_code(context, row.carrier_id),
            str(row.visits),
            str(row.average_dwell_minutes),
            str(row.longest_dwell_minutes),
            str(row.open_visits),
        ),
    )


def _dwell_by_month(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = dwell_months_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        **window(context, args),
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_dwell_months(rows),
            args.export_path,
            "wrote dwell",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        lambda row: {"month_start": row[0].isoformat(), **reports_payloads.dwell_payload(row[1])},
        ("MONTH", "CARRIER", "VISITS", "AVG MIN", "LONGEST MIN", "OPEN"),
        cells=lambda row: (
            row[0].isoformat()[:7],
            reports_shared.carrier_code(context, row[1].carrier_id),
            str(row[1].visits),
            str(row[1].average_dwell_minutes),
            str(row[1].longest_dwell_minutes),
            str(row[1].open_visits),
        ),
    )


def _exposure(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    as_of = local_instant(context, args.as_of)
    rows = exposure_report(
        context.database, args.facility_id, as_of=as_of, carrier_id=args.carrier_id
    )
    if args.out is not None:
        page = render_exposure(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
            carrier_names={
                carrier.id: carrier.name
                for carrier in repositories.carriers.list_all(context.database)
            },
        )
        return write_page(
            out, page, args.out, "wrote what is accruing", force=getattr(args, "force", False)
        )
    if args.by_carrier:
        return _exposure_by_carrier(context, args, out, rows=rows)
    if args.export_path is not None:
        return write_page(
            out,
            export_exposure(rows),
            args.export_path,
            "wrote what is accruing",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.exposure_payload,
        ("TRAILER", "ARRIVED", "MINUTES", "BILLABLE MIN", "ACCRUED"),
        cells=lambda row: (
            row.trailer_number,
            moment(row.arrival_at, context.zone),
            str(row.dwell_minutes),
            str(row.billable_minutes),
            money(row.accrued_cents),
        ),
    )


def _overstay(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = overstay_report(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        carrier_id=args.carrier_id,
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_overstay(rows),
            args.export_path,
            "wrote the overstays",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.overstay_payload,
        ("TRAILER", "ARRIVED", "FREE MIN", "OVER MIN", "ACCRUED"),
        cells=lambda row: (
            row.trailer_number,
            moment(row.arrival_at, context.zone),
            str(row.free_minutes),
            str(row.minutes_over_free),
            money(row.accrued_cents),
        ),
    )


def _exposure_by_carrier(
    context: Context,
    args: argparse.Namespace,
    out: TextIO,
    *,
    rows: list[ExposureRow],
) -> int:
    """What each carrier's trailers are accruing, as a file, JSON or a table."""

    rolled = exposure_by_carrier(rows=rows)
    if args.export_path is not None:
        return write_page(
            out,
            export_exposure_by_carrier(rolled),
            args.export_path,
            "wrote what is accruing",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": carrier.carrier_id,
                    "trailers": carrier.trailers,
                    "billable_minutes": carrier.billable_minutes,
                    "accrued_cents": carrier.accrued_cents,
                    "oldest_dwell_minutes": carrier.oldest_dwell_minutes,
                }
                for carrier in rolled
            ],
        )
    if not rolled:
        out.write("nothing is standing on site\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", "TRAILERS", "BILLABLE MIN", "ACCRUED", "LONGEST MIN"),
            [
                (
                    reports_shared.carrier_code(context, carrier.carrier_id),
                    str(carrier.trailers),
                    str(carrier.billable_minutes),
                    money(carrier.accrued_cents),
                    str(carrier.oldest_dwell_minutes),
                )
                for carrier in rolled
            ],
        )
        + "\n"
    )
    out.write(f"accruing in all {money(sum(carrier.accrued_cents for carrier in rolled))}\n")
    return int(ExitStatus.OK)
