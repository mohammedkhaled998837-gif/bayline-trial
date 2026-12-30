"""Shipment commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import (
    Context,
    ExitStatus,
    moment,
    non_negative_int,
    table,
    write_json,
)
from bayline.cli.render import detail_page, emit, with_facts
from bayline.domain.shipments import SHIPMENT_DIRECTIONS, SHIPMENT_STATUSES, Shipment
from bayline.services.shipments import (
    advance_shipment,
    create_shipment,
    list_shipments,
    shipment_view,
)


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``shipment`` command group."""

    group = subparsers.add_parser("shipment", help="manage the freight behind appointments")
    actions = group.add_subparsers(dest="shipment_command", metavar="ACTION")

    add = actions.add_parser("add", help="register a shipment")
    add.add_argument("--facility", required=True, dest="facility_id")
    add.add_argument("--carrier", required=True, dest="carrier_id")
    add.add_argument("--reference", required=True)
    add.add_argument("--direction", required=True, choices=SHIPMENT_DIRECTIONS)
    add.add_argument("--trailer", required=True, dest="trailer_number")
    add.add_argument("--seal", default=None, dest="seal_number")
    add.add_argument("--pieces", default=0, type=non_negative_int)
    add.add_argument("--weight-lb", default=0, type=non_negative_int)
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list shipments at a facility")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.add_argument("--status", default=None, choices=SHIPMENT_STATUSES)
    listing.set_defaults(handler=_list)

    show = actions.add_parser("show", help="read one shipment and what is booked for it")
    show.add_argument("--id", required=True, dest="shipment_id")
    show.set_defaults(handler=_show)

    advance = actions.add_parser("advance", help="move a shipment to its next status")
    advance.add_argument("--id", required=True, dest="shipment_id")
    advance.add_argument("--status", required=True, choices=SHIPMENT_STATUSES)
    advance.set_defaults(handler=_advance)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    shipment = create_shipment(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        reference=args.reference,
        direction=args.direction,
        trailer_number=args.trailer_number,
        seal_number=args.seal_number,
        pieces=args.pieces,
        weight_lb=args.weight_lb,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(shipment),
        text=f"created shipment {shipment.reference} ({shipment.id})\n",
    )


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    shipments = list_shipments(context.database, args.facility_id, status=args.status)
    if context.as_json:
        return write_json(out, [payload(shipment) for shipment in shipments])
    rows = [
        (
            shipment.reference,
            shipment.direction,
            shipment.trailer_number,
            str(shipment.pieces),
            shipment.status,
            shipment.id,
        )
        for shipment in shipments
    ]
    out.write(table(("REFERENCE", "DIRECTION", "TRAILER", "PIECES", "STATUS", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    view = shipment_view(context.database, args.shipment_id)
    shipment = view.shipment
    if context.as_json:
        data = with_facts(
            payload(shipment),
            {
                "facility_code": view.facility_code,
                "carrier_code": view.carrier_code,
                "appointments": [
                    {
                        "id": appointment.id,
                        "window_start": appointment.window_start.isoformat(),
                        "window_end": appointment.window_end.isoformat(),
                        "kind": appointment.kind,
                        "status": appointment.status,
                    }
                    for appointment in view.appointments
                ],
            },
        )
        return write_json(out, data)
    facts = (
        ("status", shipment.status),
        ("direction", shipment.direction),
        ("facility", view.facility_code),
        ("carrier", view.carrier_code),
        ("trailer", shipment.trailer_number),
        ("seal", shipment.seal_number or "-"),
        ("pieces", str(shipment.pieces)),
        ("weight", f"{shipment.weight_lb} lb"),
    )
    lines = detail_page(f"shipment {shipment.reference} ({shipment.id})", facts, width=10)
    if view.appointments:
        lines.append("")
        lines.append(
            table(
                ("START", "END", "KIND", "STATUS"),
                [
                    (
                        moment(appointment.window_start, context.zone),
                        moment(appointment.window_end, context.zone),
                        appointment.kind,
                        appointment.status,
                    )
                    for appointment in view.appointments
                ],
            )
        )
    else:
        lines.append("")
        lines.append("nothing booked for this load yet")
    out.write("\n".join(lines) + "\n")
    return int(ExitStatus.OK)


def _advance(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    shipment = advance_shipment(
        context.database, args.shipment_id, status=args.status, actor=context.actor
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(shipment),
        text=f"shipment {shipment.reference} is now {shipment.status}\n",
    )


def payload(shipment: Shipment) -> dict[str, object]:
    """The JSON shape of a shipment."""

    return {
        "id": shipment.id,
        "facility_id": shipment.facility_id,
        "carrier_id": shipment.carrier_id,
        "reference": shipment.reference,
        "direction": shipment.direction,
        "trailer_number": shipment.trailer_number,
        "seal_number": shipment.seal_number,
        "pieces": shipment.pieces,
        "weight_lb": shipment.weight_lb,
        "status": shipment.status,
    }
