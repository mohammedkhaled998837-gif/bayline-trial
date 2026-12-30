"""Template commands: the standing weekly bookings."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, non_negative_int, table
from bayline.cli.parsing import local_day, positive_int
from bayline.cli.render import dump, emit
from bayline.domain.appointments import APPOINTMENT_KINDS
from bayline.domain.templates import TEMPLATE_STATUSES, Template
from bayline.services.templates import (
    create_template,
    list_templates,
    materialise_week,
    retire_template,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``template`` command group."""

    group = subparsers.add_parser("template", help="manage recurring weekly bookings")
    actions = group.add_subparsers(dest="template_command", metavar="ACTION")

    add = actions.add_parser("add", help="book the same window every week")
    add.add_argument("--facility", required=True, dest="facility_id")
    add.add_argument("--carrier", required=True, dest="carrier_id")
    add.add_argument("--door", default=None, dest="door_id")
    add.add_argument("--kind", required=True, choices=APPOINTMENT_KINDS)
    add.add_argument("--weekday", required=True, type=positive_int, help="1 is Monday, 7 is Sunday")
    add.add_argument(
        "--start",
        required=True,
        dest="start_minute",
        type=non_negative_int,
        help="minutes from midnight; 0 is midnight",
    )
    add.add_argument("--duration", required=True, type=positive_int, help="minutes on the door")
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list the standing bookings at a facility")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.add_argument("--status", default=None, choices=TEMPLATE_STATUSES)
    listing.set_defaults(handler=_list)

    retire = actions.add_parser("retire", help="stop a standing booking producing new appointments")
    retire.add_argument("--id", required=True, dest="template_id")
    retire.set_defaults(handler=_retire)

    apply = actions.add_parser(
        "apply", help="turn the standing bookings into a week of appointments"
    )
    apply.add_argument("--facility", required=True, dest="facility_id")
    apply.add_argument("--week-start", required=True, dest="week_start", help="YYYY-MM-DD")
    apply.set_defaults(handler=_apply)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    template = create_template(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        kind=args.kind,
        weekday=args.weekday,
        start_minute=args.start_minute,
        duration_minutes=args.duration,
        door_id=args.door_id,
        actor=context.actor,
    )
    return _show(context, out, template, "books")


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    templates = list_templates(context.database, args.facility_id, status=args.status)
    return emit(
        out,
        as_json=context.as_json,
        data=[payload(template) for template in templates],
        text=table(
            ("ID", "WEEKDAY", "START", "MINUTES", "KIND", "STATUS"),
            [
                (
                    template.id,
                    str(template.weekday),
                    str(template.start_minute),
                    str(template.duration_minutes),
                    template.kind,
                    template.status,
                )
                for template in templates
            ],
        ),
    )


def _retire(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    template = retire_template(context.database, args.template_id, actor=context.actor)
    return _show(context, out, template, "is now")


def _apply(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    results = materialise_week(
        context.database,
        args.facility_id,
        week_start=local_day(args.week_start),
        actor=context.actor,
    )
    booked = sum(1 for result in results if result.booked)
    skipped = sum(1 for result in results if result.skipped)
    refused = len(results) - booked - skipped
    if context.as_json:
        out.write(
            dump(
                [
                    {
                        "template_id": result.template_id,
                        "day": result.day.isoformat(),
                        "appointment_id": result.appointment_id,
                        "refused_because": result.refused_because,
                        "skipped_because": result.skipped_because,
                    }
                    for result in results
                ]
            )
            + "\n"
        )
        return int(ExitStatus.OK)
    if not results:
        out.write("no active template falls in that week\n")
        return int(ExitStatus.OK)
    out.write(
        table(
            ("TEMPLATE", "DAY", "APPOINTMENT", "OUTCOME"),
            [
                (
                    result.template_id,
                    result.day.isoformat(),
                    result.appointment_id or "-",
                    result.skipped_because or result.refused_because or "-",
                )
                for result in results
            ],
        )
        + "\n"
    )
    out.write(f"{booked} booked, {refused} refused, {skipped} skipped\n")
    return int(ExitStatus.OK)


def _show(context: Context, out: TextIO, template: Template, verb: str) -> int:
    """Write one template, saying what just happened to it."""

    return emit(
        out,
        as_json=context.as_json,
        data=payload(template),
        text=f"template {template.id} {verb} {template.status} on weekday {template.weekday}",
    )


def payload(template: Template) -> dict[str, object]:
    """The JSON shape of a template."""

    return {
        "id": template.id,
        "facility_id": template.facility_id,
        "carrier_id": template.carrier_id,
        "door_id": template.door_id,
        "kind": template.kind,
        "weekday": template.weekday,
        "start_minute": template.start_minute,
        "duration_minutes": template.duration_minutes,
        "status": template.status,
    }
