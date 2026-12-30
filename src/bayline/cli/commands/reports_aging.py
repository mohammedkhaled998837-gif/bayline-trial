"""The aging report: the money owed today, per carrier, and the trend that shows it ageing.

The three cuts answer the same question at three distances - the site today, one carrier
today, and the last few closes - so they live together and read the one ageing calculation
the service layer owns. Kept out of the money commands because the trend is a page of its
own rather than a column of the period reports.
"""

from __future__ import annotations

import argparse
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
    write_page,
)
from bayline.cli.commands.reports_aging_trend import months, quarters
from bayline.domain.documents_ledger import render_aging
from bayline.domain.reports_money_aging import (
    AgingBucket,
)
from bayline.services.exchange_export_held import (
    export_aging,
)
from bayline.services.exchange_export_rollups import (
    export_aging_by_carrier,
)
from bayline.services.reports_carriers import aging_by_carrier_report, aging_report


def aging(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """`report aging`: the money owed today, one carrier's share of it, or the trend."""

    trends = [args.by_month, args.by_quarter]
    if args.by_carrier and any(trends):
        raise ValidationError("give --by-carrier or --by-month (or --by-quarter), not both")
    if sum(1 for trend in trends if trend) > 1:
        raise ValidationError("give --by-month or --by-quarter, not both")
    if args.by_month:
        return months(context, args, out)
    if args.by_quarter:
        return quarters(context, args, out)
    if args.by_carrier:
        return by_carrier(context, args, out)
    return _period(context, args, out)


def _period(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The age bands as they stand at the moment asked for."""
    reports_shared.one_output(args)

    rows = aging_report(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        carrier_id=args.carrier_id,
    )
    if args.out is not None:
        page = render_aging(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=local_instant(context, args.as_of),
        )
        return write_page(
            out, page, args.out, "wrote the aging report", force=getattr(args, "force", False)
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_aging(
                context.database,
                args.facility_id,
                as_of=local_instant(context, args.as_of),
                carrier_id=args.carrier_id,
            ),
            args.export_path,
            "wrote the aging report",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(out, [_payload(row) for row in rows])
    out.write(
        table(
            ("BUCKET", "INVOICES", "OUTSTANDING", "PROMISED"),
            [
                (
                    row.label,
                    str(row.invoice_count),
                    money(row.total_cents),
                    money(row.promised_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def by_carrier(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Each carrier's share of what is owed, aged in the site's own bands."""

    if args.export_path is not None:
        return write_page(
            out,
            export_aging_by_carrier(
                context.database,
                args.facility_id,
                as_of=local_instant(context, args.as_of),
                carrier_id=args.carrier_id,
            ),
            args.export_path,
            "wrote the aging roll-up",
            force=getattr(args, "force", False),
        )
    rolled = aging_by_carrier_report(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        carrier_id=args.carrier_id,
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": carrier.carrier_id,
                    "total_cents": carrier.total_cents,
                    "oldest_band": carrier.oldest_label,
                    "promised_cents": sum(bucket.promised_cents for bucket in carrier.buckets),
                    "buckets": [
                        {
                            "label": bucket.label,
                            "total_cents": bucket.total_cents,
                            "promised_cents": bucket.promised_cents,
                        }
                        for bucket in carrier.buckets
                    ],
                }
                for carrier in rolled
            ],
        )
    labels = [bucket.label for bucket in rolled[0].buckets] if rolled else []
    if not rolled:
        out.write("nothing is outstanding\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("CARRIER", *labels, "TOTAL", "PROMISED"),
            [
                (
                    reports_shared.carrier_code(context, carrier.carrier_id),
                    *[money(bucket.total_cents) for bucket in carrier.buckets],
                    money(carrier.total_cents),
                    money(sum(bucket.promised_cents for bucket in carrier.buckets)),
                )
                for carrier in rolled
            ],
        )
        + "\n"
    )
    out.write(f"outstanding in all {money(sum(carrier.total_cents for carrier in rolled))}\n")
    return int(ExitStatus.OK)


def _payload(row: AgingBucket) -> dict[str, object]:
    """One age band as JSON, the same three fields the table prints."""

    return {
        "label": row.label,
        "invoice_count": row.invoice_count,
        "total_cents": row.total_cents,
        "promised_cents": row.promised_cents,
    }


# The handler the report group attaches for `report aging`.
handler = aging
