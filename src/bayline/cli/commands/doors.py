"""Door commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, table, write_json
from bayline.cli.render import dump, emit, emit_line
from bayline.domain.doors import DOOR_KINDS, Door
from bayline.services.doors import change_door_status, create_door, list_doors


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``door`` command group."""

    group = subparsers.add_parser("door", help="manage dock, yard and gate positions")
    actions = group.add_subparsers(dest="door_command", metavar="ACTION")

    add = actions.add_parser("add", help="register a door at a facility")
    add.add_argument("--facility", required=True, dest="facility_id")
    add.add_argument("--code", required=True, help="code painted on the door, e.g. DOCK-3")
    add.add_argument("--kind", required=True, choices=DOOR_KINDS)
    add.add_argument("--trailer-limit-ft", required=True, type=int)
    add.add_argument("--hazmat", action="store_true", help="the door accepts hazardous loads")
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list the doors of one facility")
    listing.add_argument("--facility", required=True, dest="facility_id")
    listing.set_defaults(handler=_list)

    close = actions.add_parser("close", help="take a door out of service")
    close.add_argument("--id", required=True, dest="door_id")
    close.set_defaults(handler=_close)

    open_door = actions.add_parser("open", help="return a door to service")
    open_door.add_argument("--id", required=True, dest="door_id")
    open_door.set_defaults(handler=_open)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    door = create_door(
        context.database,
        facility_id=args.facility_id,
        code=args.code,
        kind=args.kind,
        trailer_limit_ft=args.trailer_limit_ft,
        hazmat_allowed=args.hazmat,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=payload(door),
        text=f"created door {door.code} ({door.id})\n",
    )


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    doors = list_doors(context.database, args.facility_id)
    if context.as_json:
        return write_json(out, [payload(door) for door in doors])
    rows = [
        (
            door.code,
            door.kind,
            f"{door.trailer_limit_ft} ft",
            "yes" if door.hazmat_allowed else "no",
            door.status,
            door.id,
        )
        for door in doors
    ]
    out.write(table(("CODE", "KIND", "LIMIT", "HAZMAT", "STATUS", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _close(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    door = change_door_status(
        context.database, args.door_id, status="out_of_service", actor=context.actor
    )
    return emit_line(out, _status_line(door, context.as_json))


def _open(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    door = change_door_status(context.database, args.door_id, status="active", actor=context.actor)
    return emit_line(out, _status_line(door, context.as_json))


def _status_line(door: Door, as_json: bool) -> str:
    if as_json:
        return dump(payload(door))
    return f"door {door.code} is now {door.status}"


def payload(door: Door) -> dict[str, object]:
    """The JSON shape of a door."""

    return {
        "id": door.id,
        "facility_id": door.facility_id,
        "code": door.code,
        "kind": door.kind,
        "trailer_limit_ft": door.trailer_limit_ft,
        "hazmat_allowed": door.hazmat_allowed,
        "status": door.status,
    }
