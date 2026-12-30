"""Gate events and the visits they add up to.

A trailer's stay at a facility is not stored as a row: it is the interval
between an arrival event and the matching departure event for the same trailer.
Keeping the events raw means a mis-scanned departure can be corrected by
recording the true one, and every correction stays visible in the event list.

Yard moves are recorded because operators need them for yard planning, but they
never change dwell: only arrival and departure bound the detention clock.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from bayline.domain.validation import require_choice, require_text
from bayline.errors import ConflictError, validation_failure

GATE_EVENT_KINDS = ("arrival", "yard_in", "yard_out", "departure", "correction")
OPENING_KINDS = ("arrival",)
CLOSING_KINDS = ("departure",)
CORRECTION_KINDS = ("correction",)


@dataclass(frozen=True, slots=True)
class GateEvent:
    """One recorded movement at the gate."""

    id: str
    facility_id: str
    appointment_id: str | None
    carrier_id: str
    trailer_number: str
    kind: str
    occurred_at: datetime
    recorded_at: datetime
    actor: str


@dataclass(frozen=True, slots=True)
class GateEventDraft:
    """Validated values for an event that has not been stored yet."""

    facility_id: str
    appointment_id: str | None
    carrier_id: str
    trailer_number: str
    kind: str
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class Visit:
    """One trailer's stay, from arrival to departure (or still open)."""

    trailer_number: str
    facility_id: str
    carrier_id: str
    appointment_id: str | None
    arrival_at: datetime
    departure_at: datetime | None

    @property
    def is_open(self) -> bool:
        """Report whether the trailer has not left yet."""

        return self.departure_at is None

    def dwell_minutes(self, *, as_of: datetime) -> int:
        """Minutes on site, measured to departure or to ``as_of`` while open."""

        end = self.departure_at or as_of
        if end < self.arrival_at:
            raise validation_failure("as_of", "is before the arrival")
        return int((end - self.arrival_at).total_seconds() // 60)


def draft_gate_event(
    *,
    facility_id: str,
    appointment_id: str | None,
    carrier_id: str,
    trailer_number: object,
    kind: object,
    occurred_at: datetime,
) -> GateEventDraft:
    """Validate one gate event."""

    if occurred_at.tzinfo is None:
        raise validation_failure("occurred_at", "must carry a UTC offset")
    return GateEventDraft(
        facility_id=facility_id,
        appointment_id=appointment_id,
        carrier_id=carrier_id,
        trailer_number=require_text(trailer_number, "trailer_number", max_length=20).upper(),
        kind=require_choice(kind, "kind", GATE_EVENT_KINDS),
        occurred_at=occurred_at,
    )


def _missing_arrival(
    *,
    trailer: str,
    at: datetime,
    ordered: list[GateEvent],
    position: int,
    closed: list[Visit],
) -> ConflictError:
    """Why a departure cannot be paired, said as the thing the operator has to fix.

    A departure with no open stay has three causes and they need three different answers: the
    trailer never arrived, the arrival was keyed with a later time than the departure, or the
    trailer already left and a second stay needs its own arrival. Reporting all three as "no
    recorded arrival" sends an operator looking for a missing arrival that is on the screen,
    so the refusal names the times it found and which of the three it is.
    """

    later = [
        event
        for event in ordered[position + 1 :]
        if event.trailer_number == trailer and event.kind in OPENING_KINDS
    ]
    if later:
        arrival = later[0].occurred_at
        return ConflictError(
            f"trailer {trailer} departed at {at.isoformat()}, before its arrival at "
            f"{arrival.isoformat()}: check the two times, then correct the departure",
        )
    if closed:
        last = closed[-1]
        return ConflictError(
            f"trailer {trailer} already left at "
            f"{last.departure_at.isoformat() if last.departure_at else at.isoformat()}; "
            "record a new arrival before another departure",
        )
    return ConflictError(
        f"trailer {trailer} departed at {at.isoformat()} without a recorded arrival",
    )


def build_visits(events: list[GateEvent]) -> list[Visit]:
    """Pair arrivals with departures, refusing ambiguous sequences."""

    ordered = sorted(events, key=lambda event: (event.occurred_at, event.id))
    open_visits: dict[str, Visit] = {}
    visits: list[Visit] = []
    for event in ordered:
        trailer = event.trailer_number
        if event.kind in OPENING_KINDS:
            if trailer in open_visits:
                raise ConflictError(
                    f"trailer {trailer} arrived at {event.occurred_at.isoformat()} while already "
                    f"on site since {open_visits[trailer].arrival_at.isoformat()}",
                )
            open_visits[trailer] = Visit(
                trailer_number=trailer,
                facility_id=event.facility_id,
                carrier_id=event.carrier_id,
                appointment_id=event.appointment_id,
                arrival_at=event.occurred_at,
                departure_at=None,
            )
        elif event.kind in CLOSING_KINDS:
            current = open_visits.pop(trailer, None)
            if current is None:
                raise _missing_arrival(
                    trailer=trailer,
                    at=event.occurred_at,
                    ordered=ordered,
                    position=ordered.index(event),
                    closed=[visit for visit in visits if visit.trailer_number == trailer],
                )
            visits.append(
                Visit(
                    trailer_number=trailer,
                    facility_id=current.facility_id,
                    carrier_id=current.carrier_id,
                    appointment_id=current.appointment_id,
                    arrival_at=current.arrival_at,
                    departure_at=event.occurred_at,
                )
            )
        elif event.kind in CORRECTION_KINDS:
            closed = [visit for visit in visits if visit.trailer_number == trailer]
            if not closed:
                raise ConflictError(
                    f"trailer {trailer} has no departure to correct at "
                    f"{event.occurred_at.isoformat()}",
                )
            last = closed[-1]
            visits[visits.index(last)] = replace(last, departure_at=event.occurred_at)
        else:
            if trailer not in open_visits:
                raise ConflictError(
                    f"trailer {trailer} recorded a {event.kind} at "
                    f"{event.occurred_at.isoformat()} while not on site",
                )
    visits.extend(open_visits.values())
    visits.sort(key=lambda visit: (visit.arrival_at, visit.trailer_number))
    return visits
