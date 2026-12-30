"""The yard reports: how the doors were used and what is standing on the site.

Booked minutes, the hour-by-hour profile, dwell, what is accruing, the days a door sat
empty and the trailers already past their free time. They read the same door, booking
and visit rows the invoice does, so the operational page and the bill cannot disagree.
"""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import reports_payloads, reports_shared
from bayline.cli.commands.kit import Context, local_instant, moment, non_negative_int, write_page
from bayline.cli.commands.reports_shared import add_window, render_rows, window
from bayline.cli.commands.reports_yard_detention import _dwell, _exposure, _overstay
from bayline.cli.commands.reports_yard_peak import _peak
from bayline.services.exchange_export_doors import (
    export_off_hours,
    export_utilization,
)
from bayline.services.exchange_export_dwell import (
    export_idle,
)
from bayline.services.reports_doors import (
    door_idle_report,
    door_utilization_report,
    dormant_doors_report,
    duplicate_carriers_report,
    off_hours_report,
)


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the yard reports to the ``report`` group."""

    utilization = actions.add_parser("utilization", help="booked time per door")
    add_window(utilization)
    utilization.add_argument(
        "--export", default=None, dest="export_path", help="write the utilization rows as CSV"
    )
    reports_shared.add_force(utilization)
    utilization.set_defaults(handler=_utilization)

    peak = actions.add_parser("peak", help="booked against open minutes, hour by hour")
    add_window(peak)
    peak.add_argument(
        "--by-weekday",
        action="store_true",
        help="split the profile by weekday instead of summing the range",
    )
    peak.add_argument(
        "--export", default=None, dest="export_path", help="write the load profile as CSV"
    )
    reports_shared.add_force(peak)
    peak.set_defaults(handler=_peak)

    dwell = actions.add_parser("dwell", help="how long trailers stayed, per carrier")
    dwell.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    dwell.add_argument(
        "--export", default=None, dest="export_path", help="write the dwell rows as CSV"
    )
    reports_shared.add_force(dwell)
    dwell.add_argument(
        "--by-month",
        action="store_true",
        dest="by_month",
        help="cut dwell by the calendar month each trailer arrived in",
    )
    add_window(dwell)
    dwell.set_defaults(handler=_dwell)

    exposure = actions.add_parser("exposure", help="detention accruing on trailers still on site")
    exposure.add_argument("--facility", required=True, dest="facility_id")
    exposure.add_argument("--as-of", required=True, dest="as_of")
    exposure.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    exposure.add_argument(
        "--out", default=None, help="write what is accruing as a page instead of a table"
    )
    reports_shared.add_force(exposure)
    exposure.add_argument(
        "--by-carrier", action="store_true", dest="by_carrier", help="roll the rows up per carrier"
    )
    exposure.add_argument(
        "--export",
        default=None,
        dest="export_path",
        help="write what is accruing as CSV, rolled up when --by-carrier is given",
    )
    exposure.set_defaults(handler=_exposure)
    dormant = actions.add_parser("dormant", help="doors with no booking in the last days")
    dormant.add_argument("--facility", required=True, dest="facility_id")
    dormant.add_argument("--as-of", required=True, dest="as_of")
    dormant.add_argument(
        "--days",
        type=non_negative_int,
        default=30,
        help="how far back the silence is measured (default: 30)",
    )
    dormant.add_argument(
        "--export", default=None, dest="export_path", help="write the doors as CSV"
    )
    reports_shared.add_force(dormant)
    dormant.set_defaults(handler=_dormant)
    off_hours = actions.add_parser("off-hours", help="bookings that no longer fit the calendar")
    add_window(off_hours)
    off_hours.add_argument(
        "--export", default=None, dest="export_path", help="write the bookings as CSV"
    )
    reports_shared.add_force(off_hours)
    off_hours.set_defaults(handler=_off_hours)
    duplicates = actions.add_parser("duplicates", help="carriers sharing an email or an SCAC")
    duplicates.set_defaults(handler=_duplicates)
    _add_yard_reports(actions)


def _utilization(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = door_utilization_report(context.database, args.facility_id, **window(context, args))
    if args.export_path is not None:
        return write_page(
            out,
            export_utilization(rows),
            args.export_path,
            "wrote utilization",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.utilization_payload,
        ("DOOR", "BOOKINGS", "BOOKED MIN", "AVAILABLE MIN", "USE"),
        cells=lambda row: (
            row.door_code,
            str(row.appointments),
            str(row.booked_minutes),
            str(row.available_minutes),
            reports_shared.percent_text(row.utilization_basis_points),
        ),
    )


def _add_yard_reports(actions: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    """The two reports that read the yard rather than the books."""

    idle = actions.add_parser("idle", help="days each door sat with nothing booked")
    add_window(idle)
    idle.add_argument(
        "--export", default=None, dest="export_path", help="write the empty days as CSV"
    )
    reports_shared.add_force(idle)
    idle.set_defaults(handler=_idle)

    overstay = actions.add_parser("overstay", help="trailers past their free time, still on site")
    overstay.add_argument("--facility", required=True, dest="facility_id")
    overstay.add_argument("--as-of", required=True, dest="as_of")
    overstay.add_argument("--carrier", default=None, dest="carrier_id", help="only this carrier")
    overstay.add_argument(
        "--export", default=None, dest="export_path", help="write the trailers as CSV"
    )
    reports_shared.add_force(overstay)
    overstay.set_defaults(handler=_overstay)


def _off_hours(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = off_hours_report(context.database, args.facility_id, **window(context, args))
    if args.export_path is not None:
        return write_page(
            out,
            export_off_hours(rows),
            args.export_path,
            "wrote the bookings",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.off_hours_payload,
        ("CARRIER", "DOOR", "STARTS", "ENDS", "WHY"),
        cells=lambda row: (
            row.carrier_code,
            row.door_code or "-",
            moment(row.window_start, context.zone),
            moment(row.window_end, context.zone),
            row.reason,
        ),
    )


def _duplicates(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = duplicate_carriers_report(context.database)
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.duplicate_payload,
        ("FIELD", "SHARED VALUE", "CARRIERS"),
        cells=lambda row: (row.field, row.value, ", ".join(row.carrier_codes)),
    )


def _dormant(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = dormant_doors_report(
        context.database, args.facility_id, as_of=local_instant(context, args.as_of), days=args.days
    )
    if args.export_path is not None:
        return write_page(
            out,
            export_idle(rows),
            args.export_path,
            "wrote the quiet doors",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.idle_payload,
        ("DOOR", "DAYS", "IDLE DAYS", "LONGEST RUN", "BOOKED MIN"),
        cells=lambda row: (
            row.door_code,
            str(row.days),
            str(row.idle_days),
            str(row.longest_idle_run),
            str(row.booked_minutes),
        ),
    )


def _idle(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    rows = door_idle_report(context.database, args.facility_id, **window(context, args))
    if args.export_path is not None:
        return write_page(
            out,
            export_idle(rows),
            args.export_path,
            "wrote the empty days",
            force=getattr(args, "force", False),
        )
    return render_rows(
        context,
        out,
        rows,
        reports_payloads.idle_payload,
        ("DOOR", "DAYS", "IDLE DAYS", "LONGEST RUN", "BOOKED MIN"),
        cells=lambda row: (
            row.door_code,
            str(row.days),
            str(row.idle_days),
            str(row.longest_idle_run),
            str(row.booked_minutes),
        ),
    )
