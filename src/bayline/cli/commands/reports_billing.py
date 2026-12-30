"""The money reports that read a period of billing: tax, credits and unissued drafts."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_payloads
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    day_text,
    local_instant,
    moment,
    money,
    table,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import add_window, render_rows, window
from bayline.domain.reports_billing import (
    CreditRow,
    credits_by_reason,
)
from bayline.services.exchange_export_cuts import (
    export_credits,
    export_line_mix,
    export_tax,
    export_tax_months,
    export_tax_sites,
    export_unbilled,
)
from bayline.services.reports_billing import (
    credits_report,
    line_mix_report,
    stale_drafts_report,
    tax_by_site,
    tax_months_by_site,
    tax_months_report,
    tax_report,
    unbilled_report,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the billing-period reports to the ``report`` group."""

    stays = actions.add_parser("unbilled", help="finished stays nobody billed")
    add_window(stays)
    stays.add_argument("--export", default=None, dest="export_path", help="write the stays as CSV")
    stays.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    stays.set_defaults(handler=unbilled)

    mix = actions.add_parser("lines", help="what each kind of invoice line billed")
    add_window(mix)
    mix.add_argument("--export", default=None, dest="export_path", help="write the kinds as CSV")
    mix.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    mix.set_defaults(handler=line_mix)

    figure = actions.add_parser("tax", help="sales tax billed in a period")
    figure.add_argument("--facility", default=None, dest="facility_id")
    figure.add_argument("--start", required=True)
    figure.add_argument("--end", required=True)
    figure.add_argument(
        "--all-sites",
        action="store_true",
        dest="all_sites",
        help="one row per site, and the group's total, instead of one site",
    )
    figure.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut the tax month by month, net of the credits raised in each month",
    )
    figure.add_argument(
        "--export", default=None, dest="export_path", help="write the figure as CSV"
    )
    figure.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    figure.set_defaults(handler=tax)

    notes = actions.add_parser("credits", help="credit notes raised in a period")
    add_window(notes)
    notes.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    notes.add_argument(
        "--by-reason",
        action="store_true",
        dest="by_reason",
        help="total the notes by the reason they were given instead of listing them",
    )
    notes.add_argument("--export", default=None, dest="export_path", help="write the notes as CSV")
    notes.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    notes.set_defaults(handler=credit_notes)


def unbilled(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Finished stays nobody raised an invoice line for."""

    rows = unbilled_report(context.database, args.facility_id, **window(context, args))
    if args.export_path is not None:
        return write_page(
            out,
            export_unbilled(rows),
            args.export_path,
            "wrote the stays",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.unbilled_payload,
        ("TRAILER", "CARRIER", "DEPARTED", "DWELL MIN"),
        cells=lambda row: (
            row.trailer_number,
            row.carrier_code,
            moment(row.departure_at, context.zone),
            str(row.dwell_minutes),
        ),
    )


def _credits_by_reason(context: Context, rows: list[CreditRow], out: TextIO) -> int:
    """The same notes totalled by the reason they were given."""

    return render_rows(
        context,
        out,
        credits_by_reason(rows),
        reports_payloads.credit_reason_payload,
        ("REASON", "NOTES", "GIVEN BACK"),
        cells=lambda row: (row.reason, str(row.notes), money(row.amount_cents)),
    )


def line_mix(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """What each kind of invoice line billed in the period."""

    rows = line_mix_report(context.database, args.facility_id, **window(context, args))
    if args.export_path is not None:
        return write_page(
            out,
            export_line_mix(rows),
            args.export_path,
            "wrote the lines",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.line_kind_payload,
        ("KIND", "LINES", "MINUTES", "AMOUNT"),
        cells=lambda row: (
            row.kind,
            str(row.lines),
            str(row.minutes),
            money(row.amount_cents),
        ),
    )


def tax(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The tax billed in a period, as a table, JSON or a CSV."""
    if args.all_sites and args.by_month:
        return _tax_sites_months(context, out)
    if args.all_sites:
        return _tax_sites(context, args, out)
    if args.by_month:
        return _tax_months(context, args, out)
    found = tax_report(context.database, args.facility_id, **window(context, args))
    if args.export_path is not None:
        return write_page(
            out,
            export_tax(found),
            args.export_path,
            "wrote the tax figure",
            force=getattr(args, "force", False),
        )
    payload = {
        "invoices": found.invoices,
        "subtotal_cents": found.subtotal_cents,
        "tax_cents": found.tax_cents,
        "credited_tax_cents": found.credited_tax_cents,
        "net_tax_cents": found.net_tax_cents,
    }
    if context.as_json:
        return write_json(out, payload)
    rows = [
        ("Invoices", str(found.invoices)),
        ("Billed before tax", money(found.subtotal_cents)),
        ("Sales tax", money(found.tax_cents)),
        ("Tax credited back", money(found.credited_tax_cents)),
        ("Tax to file", money(found.net_tax_cents)),
        ("Billed with tax", money(found.subtotal_cents + found.tax_cents)),
    ]
    out.write(table(("LINE", "FIGURE"), rows) + "\n")
    return int(ExitStatus.OK)


def credit_notes(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Credit notes raised in a period, with the invoice each one reduced."""

    rows = credits_report(
        context.database, args.facility_id, carrier_id=args.carrier_id, **window(context, args)
    )
    if args.by_reason:
        return _credits_by_reason(context, rows, out)
    if args.export_path is not None:
        return write_page(
            out,
            export_credits(rows),
            args.export_path,
            "wrote the credits",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.credit_payload,
        ("NOTE", "CARRIER", "INVOICE", "RAISED", "AMOUNT", "REASON"),
        cells=lambda row: (
            row.number,
            row.carrier_code,
            row.invoice_number,
            moment(row.raised_at, context.zone),
            money(row.amount_cents + row.tax_cents),
            row.reason,
        ),
    )


def stale_drafts(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Draft invoices nobody has issued, oldest first."""
    rows = stale_drafts_report(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        days=args.days,
    )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.stale_draft_payload,
        ("INVOICE", "CARRIER", "PERIOD", "AGE DAYS", "TOTAL"),
        cells=lambda row: (
            row.number,
            row.carrier_code,
            (
                f"{day_text(row.period_start, context.zone)} "
                f"to {day_text(row.period_end, context.zone)}"
            ),
            str(row.age_days),
            money(row.total_cents),
        ),
    )


def _tax_months(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The tax month by month: the figure a return is filed from."""

    months = tax_months_report(context.database, args.facility_id, zone=context.zone)
    if args.export_path is not None:
        return write_page(
            out,
            export_tax_months(months),
            args.export_path,
            "wrote the tax by month",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "month_start": row.month_start.isoformat(),
                    "invoices": row.invoices,
                    "subtotal_cents": row.subtotal_cents,
                    "tax_cents": row.tax_cents,
                    "credited_tax_cents": row.credited_tax_cents,
                    "net_tax_cents": row.net_tax_cents,
                }
                for row in months
            ],
        )
    if not months:
        out.write("no tax was billed or credited\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("MONTH", "INVOICES", "BILLED BEFORE TAX", "TAX", "CREDITED", "TO FILE"),
            [
                (
                    row.month_start.isoformat(),
                    str(row.invoices),
                    money(row.subtotal_cents),
                    money(row.tax_cents),
                    money(row.credited_tax_cents),
                    money(row.net_tax_cents),
                )
                for row in months
            ],
        )
        + "\n"
    )
    return int(ExitStatus.OK)


def _tax_sites(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """The group's tax: each site's own figure, and the total the return is filed from."""

    sites = tax_by_site(
        context.database,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "site": code,
                    "invoices": found.invoices,
                    "subtotal_cents": found.subtotal_cents,
                    "tax_cents": found.tax_cents,
                    "credited_tax_cents": found.credited_tax_cents,
                    "net_tax_cents": found.net_tax_cents,
                }
                for code, found in sites
            ],
        )
    if args.export_path is not None:
        return write_page(
            out,
            export_tax_sites(sites),
            args.export_path,
            "wrote the group's tax",
            force=getattr(args, "force", False),
        )
    if not sites:
        out.write("there is no site to file for\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("SITE", "INVOICES", "BILLED BEFORE TAX", "TAX", "CREDITED", "TO FILE"),
            [
                (
                    code,
                    str(found.invoices),
                    money(found.subtotal_cents),
                    money(found.tax_cents),
                    money(found.credited_tax_cents),
                    money(found.net_tax_cents),
                )
                for code, found in sites
            ],
        )
        + "\n"
    )
    out.write(
        f"{sum(found.invoices for _code, found in sites)} invoices, "
        f"{money(sum(found.net_tax_cents for _code, found in sites))} to file\n"
    )
    return int(ExitStatus.OK)


def _tax_sites_months(context: Context, out: TextIO) -> int:
    """The group's tax month by month: one row per site and month, oldest month first."""

    sites = tax_months_by_site(context.database)
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "site": code,
                    "month_start": row.month_start.isoformat(),
                    "invoices": row.invoices,
                    "tax_cents": row.tax_cents,
                    "credited_tax_cents": row.credited_tax_cents,
                    "net_tax_cents": row.net_tax_cents,
                }
                for code, months in sites
                for row in months
            ],
        )
    rows = [
        (
            code,
            row.month_start.isoformat(),
            str(row.invoices),
            money(row.tax_cents),
            money(row.credited_tax_cents),
            money(row.net_tax_cents),
        )
        for code, months in sites
        for row in months
    ]
    if not rows:
        out.write("no tax was billed or credited\n")
        return int(ExitStatus.OK)
    out.write(table(("SITE", "MONTH", "INVOICES", "TAX", "CREDITED", "TO FILE"), rows) + "\n")
    return int(ExitStatus.OK)
