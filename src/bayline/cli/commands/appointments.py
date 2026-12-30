"""Appointment commands: book, list, move and advance."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands import appointment_search
from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    local_instant,
    moment,
    table,
    write_json,
    write_page,
)
from bayline.cli.parsing import local_day
from bayline.cli.render import emit
from bayline.domain.appointments import APPOINTMENT_KINDS, APPOINTMENT_STATUSES, Appointment
from bayline.domain.sheets import render_confirmation, render_day_sheet
from bayline.services.appointment_sweep import sweep_no_shows
from bayline.services.appointments import (
    advance_appointment,
    create_appointment,
    list_schedule,
    reschedule_appointment,
)
from bayline.services.sheets import booking as booking_document
from bayline.services.sheets import day_sheet


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``appointment`` command group."""

    group = subparsers.add_parser("appointment", help="book trailers into doors")
    actions = group.add_subparsers(dest="appointment_command", metavar="ACTION")

    add = actions.add_parser("add", help="book a window on a door")
    add.add_argument("--facility", required=True, dest="facility_id")
    add.add_argument("--carrier", required=True, dest="carrier_id")
    add.add_argument("--door", default=None, dest="door_id")
    add.add_argument("--shipment", default=None, dest="shipment_id")
    add.add_argument(
        "--trailer-length-ft",
        default=None,
        type=int,
        dest="trailer_length_ft",
        help="the trailer's length, so the door's limit is checked instead of assumed",
    )
    add.add_argument("--kind", required=True, choices=APPOINTMENT_KINDS)
    add.add_argument("--start", required=True)
    add.add_argument("--end", required=True)
    add.add_argument(
        "--allow-past",
        action="store_true",
        help="accept a window that has already ended, for backfilling history",
    )
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list the schedule for a window")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.add_argument("--start", required=True)
    listing.add_argument("--end", required=True)
    listing.set_defaults(handler=_list)

    move = actions.add_parser("move", help="move an appointment to a new window or door")
    move.add_argument("--id", required=True, dest="appointment_id")
    move.add_argument("--start", required=True)
    move.add_argument("--end", required=True)
    move.add_argument("--door", default=None, dest="door_id")
    move.set_defaults(handler=_move)

    sweep = actions.add_parser("sweep", help="mark overdue confirmed bookings as no-shows")
    sweep.add_argument("--facility", required=True, dest="facility_id")
    sweep.add_argument("--as-of", required=True, dest="as_of")
    sweep.add_argument(
        "--dry-run",
        action="store_true",
        help="list the bookings that would be marked without changing them",
    )
    sweep.set_defaults(handler=_sweep)

    appointment_search.register(actions)

    document = actions.add_parser("document", help="one booking as the page a carrier is sent")
    document.add_argument("--id", required=True, dest="appointment_id")
    document.add_argument("--out", default=None, help="write it to this file instead of stdout")
    document.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    document.set_defaults(handler=_document)

    sheet = actions.add_parser("sheet", help="the day's bookings as the page the gate keeps")
    sheet.add_argument("--facility", required=True, dest="facility_id")
    sheet.add_argument("--date", required=True, help="local calendar day, YYYY-MM-DD")
    sheet.add_argument("--out", default=None, help="write it to this file instead of stdout")
    sheet.add_argument(
        "--force",
        action="store_true",
        dest="force",
        help="replace the file if it is already there",
    )
    sheet.set_defaults(handler=_sheet)

    advance = actions.add_parser("advance", help="move an appointment along its lifecycle")
    advance.add_argument("--id", required=True, dest="appointment_id")
    advance.add_argument("--status", required=True, choices=APPOINTMENT_STATUSES)
    advance.set_defaults(handler=_advance)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    appointment = create_appointment(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        door_id=args.door_id,
        shipment_id=args.shipment_id,
        trailer_length_ft=args.trailer_length_ft,
        kind=args.kind,
        window_start=local_instant(context, args.start),
        window_end=local_instant(context, args.end),
        actor=context.actor,
        allow_past=args.allow_past,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(appointment, context.zone),
        text=f"booked appointment {appointment.id} ({appointment.status})\n",
    )


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    appointments = list_schedule(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    if context.as_json:
        return write_json(out, [payload(appointment, context.zone) for appointment in appointments])
    rows = [
        (
            moment(appointment.window_start, context.zone),
            moment(appointment.window_end, context.zone),
            appointment.kind,
            appointment.door_id or "-",
            appointment.status,
            appointment.id,
        )
        for appointment in appointments
    ]
    out.write(table(("START", "END", "KIND", "DOOR", "STATUS", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _move(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    appointment = reschedule_appointment(
        context.database,
        args.appointment_id,
        window_start=local_instant(context, args.start),
        window_end=local_instant(context, args.end),
        door_id=args.door_id,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(appointment, context.zone),
        text=f"moved appointment {appointment.id}\n",
    )


def _sweep(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    appointments = sweep_no_shows(
        context.database,
        args.facility_id,
        as_of=local_instant(context, args.as_of),
        actor=context.actor,
        dry_run=args.dry_run,
    )
    if context.as_json:
        return write_json(out, [payload(appointment, context.zone) for appointment in appointments])
    verb = "would mark" if args.dry_run else "marked"
    out.write(f"{verb} {len(appointments)} appointment(s) as no-show\n")
    for appointment in appointments:
        out.write(f"  {appointment.id}  {moment(appointment.window_start, context.zone)}\n")
    return int(ExitStatus.OK)


def _advance(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    appointment = advance_appointment(
        context.database, args.appointment_id, status=args.status, actor=context.actor
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(appointment, context.zone),
        text=f"appointment {appointment.id} is now {appointment.status}\n",
    )


def payload(appointment: Appointment, zone: str) -> dict[str, object]:
    """The JSON shape of an appointment."""

    return {
        "id": appointment.id,
        "facility_id": appointment.facility_id,
        "door_id": appointment.door_id,
        "carrier_id": appointment.carrier_id,
        "shipment_id": appointment.shipment_id,
        "kind": appointment.kind,
        "window_start": appointment.window_start.isoformat(),
        "window_end": appointment.window_end.isoformat(),
        "status": appointment.status,
        "local_start": moment(appointment.window_start, zone),
        "local_end": moment(appointment.window_end, zone),
    }


def _document(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    booking = booking_document(context.database, args.appointment_id)
    page = render_confirmation(booking, zone=booking.facility.timezone)
    return write_page(
        out, page, args.out, "wrote the confirmation", force=getattr(args, "force", False)
    )


def _sheet(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    sheet = day_sheet(context.database, args.facility_id, local_day(args.date))
    page = render_day_sheet(
        facility=sheet.facility,
        day=sheet.day,
        rows=sheet.rows,
        closure=sheet.closure,
    )
    return write_page(
        out,
        page,
        args.out,
        f"wrote the sheet for {sheet.day.isoformat()}",
        force=getattr(args, "force", False),
    )
