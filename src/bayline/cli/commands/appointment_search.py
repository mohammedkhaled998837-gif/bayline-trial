"""Asking which windows are still free: `appointment slots` and `appointment next`.

Both commands answer the same question about different spans - one day, or the
soonest window that fits - so they share their flags and their JSON shape, and they
live apart from the commands that change a booking.
"""

from __future__ import annotations

import argparse
from datetime import date
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, local_instant, moment, table, write_json
from bayline.cli.parsing import local_day, positive_int
from bayline.clock import format_instant
from bayline.domain.appointments import APPOINTMENT_KINDS
from bayline.domain.availability import DEFAULT_SEARCH_DAYS, DEFAULT_STEP_MINUTES, Slot
from bayline.services.availability import find_next_slots, find_slots


def register(actions: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the two ways of asking which windows are free."""

    slots = actions.add_parser("slots", help="list the windows a facility could still take")
    _search_arguments(slots)
    slots.add_argument("--date", required=True, help="local calendar day, YYYY-MM-DD")
    slots.add_argument(
        "--merge",
        action="store_true",
        help="join back-to-back starts that share the same free doors",
    )
    slots.set_defaults(handler=_slots)

    soonest = actions.add_parser("next", help="the soonest windows that fit a visit")
    _search_arguments(soonest)
    soonest.add_argument("--from", required=True, dest="first_day", help="YYYY-MM-DD")
    soonest.add_argument("--count", type=positive_int, default=1, help="how many windows to show")
    soonest.add_argument(
        "--within-days",
        type=positive_int,
        default=DEFAULT_SEARCH_DAYS,
        help="how far ahead to search",
    )
    soonest.set_defaults(handler=_next)


def _search_arguments(parser: argparse.ArgumentParser) -> None:
    """The flags both free-window searches take."""

    parser.add_argument("--facility", required=True, dest="facility_id")
    parser.add_argument(
        "--duration", required=True, type=positive_int, help="minutes the trailer needs"
    )
    parser.add_argument("--kind", default=None, choices=APPOINTMENT_KINDS)
    parser.add_argument("--door", default=None, dest="door_id")
    parser.add_argument(
        "--as-of",
        default=None,
        dest="as_of",
        help="ignore starts before this instant instead of before now",
    )
    parser.add_argument(
        "--step", type=positive_int, default=DEFAULT_STEP_MINUTES, help="minutes between starts"
    )


def slot_payload(slot: Slot, day: date | None = None) -> dict[str, object]:
    """One free window as JSON, with the day it falls on when a search spans days."""

    row: dict[str, object] = {
        "start": format_instant(slot.start),
        "end": format_instant(slot.end),
        "free_doors": list(slot.free_doors),
    }
    if day is not None:
        row["date"] = day.isoformat()
    return row


def _next(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    windows = find_next_slots(
        context.database,
        args.facility_id,
        first_day=local_day(args.first_day),
        duration_minutes=args.duration,
        count=args.count,
        within_days=args.within_days,
        kind=args.kind,
        door_id=args.door_id,
        step_minutes=args.step,
        as_of=local_instant(context, args.as_of) if args.as_of else None,
    )
    if context.as_json:
        return write_json(out, [slot_payload(slot, day) for day, slot in windows])
    if not windows:
        span = "day" if args.within_days == 1 else "days"
        out.write(f"no window fits that visit within {args.within_days} {span}\n")
        return int(ExitStatus.OK)
    rows = [
        (
            day.isoformat(),
            moment(slot.start, context.zone),
            moment(slot.end, context.zone),
            str(len(slot.free_doors)),
            ", ".join(slot.free_doors),
        )
        for day, slot in windows
    ]
    out.write(table(("DAY", "START", "END", "DOORS", "FREE ON"), rows) + "\n")
    return int(ExitStatus.OK)


def _slots(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    slots = find_slots(
        context.database,
        args.facility_id,
        day=local_day(args.date),
        duration_minutes=args.duration,
        kind=args.kind,
        door_id=args.door_id,
        step_minutes=args.step,
        as_of=local_instant(context, args.as_of) if args.as_of else None,
        merge=args.merge,
    )
    if context.as_json:
        return write_json(out, [slot_payload(slot) for slot in slots])
    if not slots:
        out.write("no window fits that visit on that day\n")
        return int(ExitStatus.OK)
    rows = [
        (
            moment(slot.start, context.zone),
            moment(slot.end, context.zone),
            str(len(slot.free_doors)),
            ", ".join(slot.free_doors),
        )
        for slot in slots
    ]
    out.write(table(("START", "END", "DOORS", "FREE ON"), rows) + "\n")
    return int(ExitStatus.OK)
