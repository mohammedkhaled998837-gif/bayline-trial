"""The money reports: what is owed, what came in, and what one carrier's account says.

These are the reports a bookkeeper reads. They are separated from the operational
ones so the module that grows when a new money question appears is this one, and
the file that answers "how busy was the dock" stays about the dock.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import (
    reports_aging,
    reports_billing,
    reports_cash,
    reports_dates,
    reports_detention,
    reports_reconciliation,
    reports_refunds,
    reports_shared,
    reports_statement,
)
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    ValidationError,
    local_instant,
    moment,
    money,
    non_negative_int,
    repositories,
    table,
    utc_now,
    write_json,
    write_page,
)
from bayline.cli.commands.reports_shared import (
    add_window,
    portfolio_payload,
    render_rows,
    window,
)
from bayline.domain.documents import (
    render_held,
)
from bayline.domain.documents_position import (
    render_drift,
    render_portfolio,
)
from bayline.domain.reports_money import (
    STALE_AFTER_DAYS,
    CashRow,
)
from bayline.services.exchange_export_held import (
    export_held,
)
from bayline.services.exchange_export_position import (
    export_drift,
    export_portfolio,
)
from bayline.services.portfolio import portfolio
from bayline.services.reports import drift_report, held_report
from bayline.services.reports_refunds import cash_report


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the money reports to the ``report`` group."""

    cash = actions.add_parser("cash", help="money that arrived in a period, applied or not")
    add_window(cash)
    cash.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    reports_cash.add_month_flag(cash)
    cash.add_argument(
        "--kind",
        default=None,
        choices=("receipt", "refund"),
        help="only money in, or only money out",
    )
    cash.set_defaults(handler=_cash)

    drift = actions.add_parser(
        "drift", help="each carrier's statement against the invoices behind it"
    )
    drift.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    drift.add_argument(
        "--as-of", default=None, dest="as_of", help="date the page, when it is not today"
    )
    drift.add_argument(
        "--out", default=None, help="write the comparison as a page instead of a table"
    )
    reports_shared.add_force(drift)
    drift.add_argument(
        "--export", default=None, dest="export_path", help="write the comparison as CSV"
    )
    drift.set_defaults(handler=_drift)

    aging = actions.add_parser("aging", help="outstanding invoices by age")
    aging.add_argument("--facility", required=True, dest="facility_id")
    aging.add_argument("--as-of", required=True, dest="as_of")
    aging.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    aging.add_argument(
        "--by-carrier", action="store_true", dest="by_carrier", help="age the money per carrier"
    )
    aging.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="the age bands at each of the last month ends, to see the money aging",
    )
    aging.add_argument(
        "--months",
        default="6",
        help="how many month ends the trend covers, ending at --as-of's month",
    )
    aging.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="the age bands at each of the last few quarter ends",
    )
    aging.add_argument(
        "--quarters",
        default="4",
        help="how many quarter ends the trend covers, ending at --as-of's quarter",
    )
    aging.add_argument(
        "--out", default=None, help="write the aging report as a page instead of a table"
    )
    reports_shared.add_force(aging)
    aging.add_argument(
        "--export", default=None, dest="export_path", help="write the aging rows as CSV"
    )
    aging.set_defaults(handler=reports_aging.handler)

    reports_reconciliation.register(actions)
    reports_dates.register(actions)
    reports_detention.register(actions)
    reports_refunds.register(actions)
    _operations(actions)


def _operations(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The operational money reports: what is billed, held and aging."""

    held = actions.add_parser("held", help="money still held on account, and for how long")
    held.add_argument("--as-of", required=True, dest="as_of")
    held.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    held.add_argument("--facility", default=None, dest="facility_id", help="only this site")
    held.add_argument("--out", default=None, help="write the list as a page instead of a table")
    reports_shared.add_force(held)
    held.add_argument("--export", default=None, dest="export_path", help="write the list as CSV")
    held.set_defaults(handler=_held)

    reports_billing.register(actions)

    drafts = actions.add_parser("stale-drafts", help="draft invoices nobody has issued")
    drafts.add_argument("--facility", required=True, dest="facility_id")
    drafts.add_argument("--as-of", required=True, dest="as_of")
    drafts.add_argument(
        "--days",
        type=non_negative_int,
        default=7,
        help="how long a draft may sit before it is listed (default: 7)",
    )
    drafts.set_defaults(handler=reports_billing.stale_drafts)

    statement = actions.add_parser("statement", help="one carrier's account over a period")
    statement.add_argument("--carrier", required=True, dest="carrier_id")
    statement.add_argument("--start", required=True)
    statement.add_argument("--end", required=True)
    statement.add_argument(
        "--by-month", action="store_true", dest="by_month", help="cut the period into months"
    )
    statement.add_argument(
        "--by-week", action="store_true", dest="by_week", help="cut the period into weeks"
    )
    statement.add_argument(
        "--by-quarter",
        action="store_true",
        dest="by_quarter",
        help="cut the period into calendar quarters",
    )
    statement.add_argument(
        "--export", default=None, dest="export_path", help="write the statement as CSV"
    )
    reports_shared.add_force(statement)
    statement.add_argument(
        "--out", default=None, help="write the statement as a page to send instead of a table"
    )
    statement.set_defaults(handler=reports_statement.statement)

    sites = actions.add_parser("portfolio", help="every site's money in one table")
    sites.add_argument("--as-of", required=True, dest="as_of")
    sites.add_argument(
        "--out", default=None, help="write the position as a page instead of a table"
    )
    reports_shared.add_force(sites)
    sites.add_argument(
        "--export", default=None, dest="export_path", help="write the position as CSV"
    )
    sites.set_defaults(handler=_portfolio)


def _held(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    as_of = local_instant(context, args.as_of)
    rows = held_report(
        context.database,
        as_of=as_of,
        carrier_id=args.carrier_id,
        facility_id=args.facility_id,
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_held(
                context.database,
                as_of=as_of,
                carrier_id=args.carrier_id,
                facility_id=args.facility_id,
            ),
            args.export_path,
            "wrote the held money rows",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        if args.facility_id is None:
            raise ValidationError("report held: --out needs --facility, one page per site")
        page = render_held(
            rows,
            facility=repositories.facilities.get(context.database, args.facility_id),
            as_of=as_of,
        )
        return write_page(
            out, page, args.out, "wrote the held money page", force=getattr(args, "force", False)
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "receipt_id": row.receipt_id,
                    "carrier_id": row.carrier_id,
                    "facility_id": row.facility_id,
                    "reference": row.reference,
                    "received_at": row.received_at.isoformat(),
                    "held_cents": row.held_cents,
                    "age_days": row.age_days,
                    "stale": row.stale,
                }
                for row in rows
            ],
        )
    if not rows:
        out.write("nothing is held on account\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("RECEIVED", "CARRIER", "REFERENCE", "HELD", "AGE"),
            [
                (
                    moment(row.received_at, context.zone),
                    reports_shared.carrier_code(context, row.carrier_id),
                    row.reference or "-",
                    money(row.held_cents),
                    f"{row.age_days}d",
                )
                for row in rows
            ],
        )
        + "\n"
    )
    stale = [row for row in rows if row.stale]
    out.write(
        f"{len(rows)} receipt(s) holding {money(sum(row.held_cents for row in rows))}; "
        f"{len(stale)} older than {STALE_AFTER_DAYS} days\n"
    )
    return int(ExitStatus.OK)


def _drift(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    rows = drift_report(context.database, carrier_id=args.carrier_id)
    if args.export_path is not None:
        return write_page(
            out,
            export_drift(context.database, carrier_id=args.carrier_id),
            args.export_path,
            "wrote the statement comparison",
            force=getattr(args, "force", False),
        )
    if args.out is not None:
        page = render_drift(
            rows,
            names={
                carrier.id: carrier.name
                for carrier in repositories.carriers.list_all(context.database)
            },
            as_of=(local_instant(context, args.as_of) if args.as_of is not None else utc_now()),
        )
        return write_page(
            out,
            page,
            args.out,
            "wrote the statement comparison",
            force=getattr(args, "force", False),
        )
    if context.as_json:
        return write_json(
            out,
            [
                {
                    "carrier_id": row.carrier_id,
                    "statement_cents": row.statement_cents,
                    "invoices_cents": row.invoices_cents,
                    "difference_cents": row.difference_cents,
                }
                for row in rows
            ],
        )
    out.write(
        table(
            ("CARRIER", "STATEMENT", "INVOICES", "DIFFERENCE"),
            [
                (
                    reports_shared.carrier_code(context, row.carrier_id),
                    money(row.statement_cents),
                    money(row.invoices_cents),
                    money(row.difference_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    drifted = [row for row in rows if not row.agrees]
    if not drifted:
        out.write(f"all {len(rows)} carrier(s) agree\n")
        return int(ExitStatus.OK)
    out.write(
        f"{len(drifted)} of {len(rows)} carrier(s) differ by "
        f"{money(sum(row.difference_cents for row in drifted))} in total\n"
    )
    return int(ExitStatus.OK)


def _cash_cut(args: argparse.Namespace, context: Context, out: TextIO) -> int | None:
    """Answer a roll-up cut of the cash report, or ``None`` when the period itself is wanted."""

    reports_shared.one_cut(args, "--by-month", "--by-quarter")
    if args.by_quarter:
        return reports_cash.quarters_report(context, args, out)
    if args.by_month:
        return reports_cash.months_report(context, args, out)
    return None


def _write_cash_rows(context: Context, out: TextIO, rows: list[CashRow]) -> None:
    """Print the period's cash rows and the three figures a bookkeeper checks them against."""

    out.write(
        table(
            ("WHEN", "KIND", "CARRIER", "REFERENCE", "AMOUNT", "APPLIED", "UNAPPLIED"),
            [
                (
                    moment(row.received_at, context.zone),
                    row.kind,
                    reports_shared.carrier_code(context, row.carrier_id),
                    row.reference or "-",
                    money(row.amount_cents),
                    money(row.applied_cents),
                    money(row.unapplied_cents),
                )
                for row in rows
            ],
        )
        + "\n"
    )
    money_in = sum(row.amount_cents for row in rows if row.kind == "receipt")
    money_out = sum(row.amount_cents for row in rows if row.kind == "refund")
    out.write(
        f"{sum(1 for row in rows if row.kind == 'receipt')} receipt(s) in {money(money_in)}, "
        f"{sum(1 for row in rows if row.kind == 'refund')} refund(s) out {money(money_out)}, "
        f"net {money(money_in - money_out)}, "
        f"{money(sum(row.unapplied_cents for row in rows))} not applied\n"
    )


def _cash(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    cut = _cash_cut(args, context, out)
    if cut is not None:
        return cut
    rows = cash_report(
        context.database,
        args.facility_id,
        carrier_id=args.carrier_id,
        kind=args.kind,
        **window(context, args),
    )
    if context.as_json:
        return write_json(out, [_cash_payload(row) for row in rows])
    _write_cash_rows(context, out, rows)
    return int(ExitStatus.OK)


def _portfolio(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    reports_shared.one_output(args)
    as_of = local_instant(context, args.as_of)
    if args.export_path is not None:
        return write_page(
            out,
            export_portfolio(context.database, as_of=as_of),
            args.export_path,
            "wrote the portfolio rows",
            force=getattr(args, "force", False),
        )
    rows = portfolio(context.database, as_of=as_of)
    if args.out is not None:
        return write_page(
            out,
            render_portfolio(rows, as_of=as_of, zone=context.zone),
            args.out,
            "wrote the portfolio page",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        portfolio_payload,
        ("SITE", "OPEN", "OUTSTANDING", "OVERDUE", "OLDEST", "DISPUTES", "ON SITE"),
        cells=lambda row: (
            row.facility.code,
            str(row.open_invoices),
            money(row.outstanding_cents),
            money(row.overdue_cents),
            f"{row.oldest_days_late}d" if row.oldest_days_late else "-",
            str(row.disputes_open),
            str(row.trailers_on_site),
        ),
    )


def _cash_payload(row: CashRow) -> dict[str, object]:
    return {
        "payment_id": row.payment_id,
        "kind": row.kind,
        "carrier_id": row.carrier_id,
        "reference": row.reference,
        "received_at": row.received_at.isoformat(),
        "amount_cents": row.amount_cents,
        "applied_cents": row.applied_cents,
        "unapplied_cents": row.unapplied_cents,
    }
