"""Gate commands: record arrivals, departures and yard moves, and read visits."""

from __future__ import annotations

import argparse
from datetime import datetime
from typing import TextIO

from bayline.cli.commands.kit import Context, ExitStatus, local_instant, moment, table, write_json
from bayline.cli.render import emit
from bayline.domain.gate import GATE_EVENT_KINDS, GateEvent, Visit
from bayline.services.gate import list_gate_events, list_visits, record_gate_event


def register(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Attach the ``gate`` command group."""

    group = subparsers.add_parser("gate", help="record what physically happened at the gate")
    actions = group.add_subparsers(dest="gate_command", metavar="ACTION")

    record = actions.add_parser("record", help="record one gate event")
    record.add_argument("--facility", required=True, dest="facility_id")
    record.add_argument("--carrier", required=True, dest="carrier_id")
    record.add_argument("--trailer", required=True, dest="trailer_number")
    record.add_argument("--kind", required=True, choices=GATE_EVENT_KINDS)
    record.add_argument("--at", required=True, dest="occurred_at")
    record.add_argument("--appointment", default=None, dest="appointment_id")
    record.set_defaults(handler=_record)

    correct = actions.add_parser(
        "correct", help="record the true departure when the first one was wrong"
    )
    correct.add_argument("--facility", required=True, dest="facility_id")
    correct.add_argument("--carrier", required=True, dest="carrier_id")
    correct.add_argument("--trailer", required=True, dest="trailer_number")
    correct.add_argument("--at", required=True, dest="occurred_at")
    correct.add_argument("--appointment", default=None, dest="appointment_id")
    correct.set_defaults(handler=_correct)

    events = actions.add_parser("events", help="list recorded events in a window")
    events.add_argument("--facility", required=True, dest="facility_id")
    events.add_argument("--start", required=True)
    events.add_argument("--end", required=True)
    events.set_defaults(handler=_events)

    visits = actions.add_parser("visits", help="list trailer visits in a window")
    visits.add_argument("--facility", required=True, dest="facility_id")
    visits.add_argument("--start", required=True)
    visits.add_argument("--end", required=True)
    visits.set_defaults(handler=_visits)


def _record(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    event = record_gate_event(
        context.database,
        facility_id=args.facility_id,
        carrier_id=args.carrier_id,
        trailer_number=args.trailer_number,
        kind=args.kind,
        occurred_at=local_instant(context, args.occurred_at),
        appointment_id=args.appointment_id,
        actor=context.actor,
    )
    return emit(
        out,
        as_json=context.as_json,
        data=event_payload(event, context.zone),
        text=f"recorded {event.kind} for trailer {event.trailer_number} ({event.id})\n",
    )


def _correct(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    """Record a correction; it is an event of its own, never an edit."""

    args.kind = "correction"
    return _record(context, args, out)


def _events(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    events = list_gate_events(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=local_instant(context, args.end),
    )
    if context.as_json:
        return write_json(out, [event_payload(event, context.zone) for event in events])
    rows = [
        (
            moment(event.occurred_at, context.zone),
            event.kind,
            event.trailer_number,
            event.actor,
            event.id,
        )
        for event in events
    ]
    out.write(table(("WHEN", "KIND", "TRAILER", "ACTOR", "ID"), rows) + "\n")
    return int(ExitStatus.OK)


def _visits(context: Context, args: argparse.Namespace, out: TextIO) -> int:
    as_of = local_instant(context, args.end)
    visits = list_visits(
        context.database,
        args.facility_id,
        start=local_instant(context, args.start),
        end=as_of,
    )
    if context.as_json:
        return write_json(out, [visit_payload(visit, as_of, context.zone) for visit in visits])
    rows = [
        (
            visit.trailer_number,
            moment(visit.arrival_at, context.zone),
            "-" if visit.departure_at is None else moment(visit.departure_at, context.zone),
            str(visit.dwell_minutes(as_of=as_of)),
            "open" if visit.is_open else "closed",
        )
        for visit in visits
    ]
    out.write(table(("TRAILER", "ARRIVED", "DEPARTED", "MINUTES", "STATE"), rows) + "\n")
    return int(ExitStatus.OK)


def event_payload(event: GateEvent, zone: str) -> dict[str, object]:
    """The JSON shape of a gate event."""

    return {
        "id": event.id,
        "facility_id": event.facility_id,
        "appointment_id": event.appointment_id,
        "carrier_id": event.carrier_id,
        "trailer_number": event.trailer_number,
        "kind": event.kind,
        "occurred_at": event.occurred_at.isoformat(),
        "local_occurred_at": moment(event.occurred_at, zone),
        "recorded_at": event.recorded_at.isoformat(),
        "actor": event.actor,
    }


def visit_payload(visit: Visit, as_of: datetime, zone: str) -> dict[str, object]:
    """The JSON shape of a visit."""

    return {
        "trailer_number": visit.trailer_number,
        "facility_id": visit.facility_id,
        "carrier_id": visit.carrier_id,
        "appointment_id": visit.appointment_id,
        "arrival_at": visit.arrival_at.isoformat(),
        "departure_at": None if visit.departure_at is None else visit.departure_at.isoformat(),
        "local_arrival_at": moment(visit.arrival_at, zone),
        "dwell_minutes": visit.dwell_minutes(as_of=as_of),
        "is_open": visit.is_open,
    }
