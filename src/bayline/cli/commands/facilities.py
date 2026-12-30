"""Facility commands."""

from __future__ import annotations

import argparse
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, repositories, table, write_json
from bayline.cli.render import dump, emit, emit_line
from bayline.domain.closures import Closure, describe, parse_day
from bayline.domain.facilities import Facility
from bayline.domain.hours import WEEKDAY_NAMES, DailyWindow, parse_window
from bayline.services.closures import close_days, list_closures, reopen_day
from bayline.services.facilities import create_facility, list_facilities, update_facility
from bayline.services.hours import operating_hours, set_operating_hours


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``facility`` command group."""

    group = subparsers.add_parser("facility", help="manage warehouse sites")
    actions = group.add_subparsers(dest="facility_command", metavar="ACTION")

    add = actions.add_parser("add", help="register a facility")
    add.add_argument("--code", required=True, help="short code painted on signs, e.g. NORTH")
    add.add_argument("--name", required=True, help="human name of the site")
    add.add_argument(
        "--timezone", required=True, dest="facility_zone", help="IANA zone of the site"
    )
    add.set_defaults(handler=_add)

    listing = actions.add_parser("list", help="list every facility")
    listing.set_defaults(handler=_list)

    show = actions.add_parser("show", help="show one facility")
    show.add_argument("--id", required=True, dest="facility_id")
    show.set_defaults(handler=_show)

    rename = actions.add_parser("update", help="rename a facility or change its zone")
    rename.add_argument("--id", required=True, dest="facility_id")
    rename.add_argument("--name", required=True)
    rename.add_argument("--timezone", dest="facility_zone", default=None)
    rename.set_defaults(handler=_update)

    hours = actions.add_parser("hours", help="read or replace the facility opening hours")
    hours_actions = hours.add_subparsers(dest="hours_command", metavar="ACTION")

    hours_show = hours_actions.add_parser("show", help="list the configured opening hours")
    hours_show.add_argument("--id", required=True, dest="facility_id")
    hours_show.set_defaults(handler=_hours_show)

    hours_set = hours_actions.add_parser("set", help="replace the opening hours")
    hours_set.add_argument("--id", required=True, dest="facility_id")
    hours_set.add_argument(
        "--window",
        action="append",
        required=True,
        dest="windows",
        metavar="WEEKDAY=HH:MM-HH:MM",
        help="one opening window, repeatable, e.g. Monday=06:00-14:00",
    )
    hours_set.set_defaults(handler=_hours_set)

    closure = actions.add_parser("closure", help="read or change the days a site is shut")
    closure_actions = closure.add_subparsers(dest="closure_command", metavar="ACTION")

    closure_add = closure_actions.add_parser("add", help="shut the site for one day")
    closure_add.add_argument("--facility", required=True, dest="facility_id")
    closure_add.add_argument("--date", required=True, dest="day", help="YYYY-MM-DD")
    closure_add.add_argument(
        "--until", default=None, dest="last_day", help="last closed day, for a holiday"
    )
    closure_add.add_argument("--reason", default=None)
    closure_add.set_defaults(handler=_closure_add)

    closure_list = closure_actions.add_parser("list", help="list the closed days")
    closure_list.add_argument("--facility", required=True, dest="facility_id")
    closure_list.add_argument("--from", default=None, dest="first_day")
    closure_list.add_argument("--to", default=None, dest="last_day")
    closure_list.set_defaults(handler=_closure_list)

    closure_remove = closure_actions.add_parser("remove", help="open a closed day again")
    closure_remove.add_argument("--id", required=True, dest="closure_id")
    closure_remove.set_defaults(handler=_closure_remove)


def _add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    facility = create_facility(
        context.database,
        code=args.code,
        name=args.name,
        timezone_name=args.facility_zone,
        actor=context.actor,
    )
    return _emit_facility(context, out, facility, "created")


def _list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    facilities = list_facilities(context.database)
    if context.as_json:
        return write_json(out, [payload(facility) for facility in facilities])
    rows = [
        (facility.code, facility.name, facility.timezone, facility.id) for facility in facilities
    ]
    out.write(table(("CODE", "NAME", "ZONE", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    facility = repositories.facilities.get(context.database, args.facility_id)
    if context.as_json:
        out.write(dump(payload(facility)) + "\n")
    else:
        out.write(f"{facility.code}  {facility.name}\n")
        out.write(f"zone: {facility.timezone}\nid: {facility.id}\n")
    return int(ExitStatus.OK)


def _update(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    facility = update_facility(
        context.database,
        args.facility_id,
        name=args.name,
        timezone_name=args.facility_zone,
        actor=context.actor,
    )
    return _emit_facility(context, out, facility, "updated")


def _hours_show(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    windows = operating_hours(context.database, args.facility_id)
    if context.as_json:
        body = dump([_window_payload(window) for window in windows])
    elif not windows:
        body = "open around the clock"
    else:
        rows = [(WEEKDAY_NAMES[window.weekday], window.label) for window in windows]
        body = table(("WEEKDAY", "HOURS"), rows)
    return emit_line(out, body)


def _hours_set(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    windows = tuple(parse_window(text) for text in args.windows)
    saved = set_operating_hours(
        context.database,
        args.facility_id,
        windows=windows,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=[_window_payload(window) for window in saved],
        text=f"set {len(saved)} opening window(s)\n",
    )


def _emit_facility(context: Context, out: TextIO, facility: Facility, verb: str) -> int:
    """Write a facility the way every command in this group writes one."""

    return emit(
        out,
        as_json=context.as_json,
        data=payload(facility),
        text=f"{verb} facility {facility.code} ({facility.id})\n",
    )


def _closure_add(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    closed = close_days(
        context.database,
        args.facility_id,
        day=args.day,
        last_day=args.last_day,
        reason=args.reason,
        actor=context.actor,
    )
    span = f"{closed[0].day.isoformat()} to {closed[-1].day.isoformat()}"
    sentence = f"closed {span}" if len(closed) > 1 else f"closed {describe(closed[0])}"
    return emit(
        out,
        as_json=context.as_json,
        data=[_closure_payload(closure) for closure in closed],
        text=f"{sentence} ({len(closed)} day{'s' if len(closed) > 1 else ''})\n",
    )


def _closure_list(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    closures = list_closures(
        context.database,
        args.facility_id,
        start=None if args.first_day is None else parse_day(args.first_day),
        end=None if args.last_day is None else parse_day(args.last_day),
    )
    if context.as_json:
        return emit_line(out, dump([_closure_payload(closure) for closure in closures]))
    if not closures:
        return emit_line(out, "no closed days")
    rows = [(closure.day.isoformat(), closure.reason or "-", closure.id) for closure in closures]
    return emit_line(out, table(("DAY", "REASON", "ID"), rows))


def _closure_remove(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    closure = reopen_day(context.database, args.closure_id, actor=context.actor)
    return _emit_closure(context, out, closure, f"reopened {closure.day.isoformat()}")


def _emit_closure(context: Context, out: TextIO, closure: Closure, sentence: str) -> int:
    """Write a closure the way both commands that change one write it."""

    return emit(
        out,
        as_json=context.as_json,
        data=_closure_payload(closure),
        text=f"{sentence} ({closure.id})\n",
    )


def _closure_payload(closure: Closure) -> dict[str, object]:
    return {
        "id": closure.id,
        "facility_id": closure.facility_id,
        "day": closure.day.isoformat(),
        "reason": closure.reason,
    }


def _window_payload(window: DailyWindow) -> dict[str, object]:
    return {
        "weekday": window.weekday,
        "weekday_name": WEEKDAY_NAMES[window.weekday],
        "opens": window.label.split("-")[0],
        "closes": window.label.split("-")[1],
    }


def payload(facility: Facility) -> dict[str, object]:
    """The JSON shape of a facility."""

    return {
        "id": facility.id,
        "code": facility.code,
        "name": facility.name,
        "timezone": facility.timezone,
        "created_at": facility.created_at.isoformat(),
        "updated_at": facility.updated_at.isoformat(),
    }
