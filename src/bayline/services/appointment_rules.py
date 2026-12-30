"""The booking rules an appointment has to pass before it is written.

A door has to exist, be in service and fit the visit; a shipment has to belong
to the same facility and carrier; two live appointments must not claim the same
door or the same carrier window. These are the checks `services.appointments`
runs on create and reschedule, kept apart so the rules read as a list.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.appointments import (
    Appointment,
    AppointmentDraft,
    door_fits,
    overlapping_carrier_bookings,
    overlapping_doors,
)
from bayline.errors import ConflictError
from bayline.store import repositories
from bayline.store.db import Database


def check_door(database: Database, draft: AppointmentDraft) -> None:
    """A booked door must exist, belong to the facility and fit the visit."""

    if draft.door_id is None:
        return
    door = repositories.doors.get(database, draft.door_id)
    if door.facility_id != draft.facility_id:
        raise ConflictError(f"door {door.code} belongs to a different facility")
    if door.status != "active":
        raise ConflictError(f"door {door.code} is out of service")
    if not door_fits(draft.kind, door.kind):
        raise ConflictError(f"a {draft.kind} visit cannot be scheduled on a {door.kind} position")
    if draft.trailer_length_ft is not None and draft.trailer_length_ft > door.trailer_limit_ft:
        # The door carries the longest trailer it takes, and a booking that names a longer one
        # is a trailer that cannot be unloaded there.
        raise ConflictError(
            f"door {door.code} takes trailers up to {door.trailer_limit_ft} ft, "
            f"and this one is {draft.trailer_length_ft} ft",
        )


def check_shipment(database: Database, draft: AppointmentDraft) -> None:
    """A booked shipment must belong to the same facility and carrier."""

    if draft.shipment_id is None:
        return
    shipment = repositories.shipments.get(database, draft.shipment_id)
    if shipment.facility_id != draft.facility_id:
        raise ConflictError(f"shipment {shipment.reference} belongs to a different facility")
    if shipment.carrier_id != draft.carrier_id:
        raise ConflictError(f"shipment {shipment.reference} belongs to a different carrier")


def candidate(
    draft: AppointmentDraft, moment: datetime, *, identifier: str = "apt_candidate"
) -> Appointment:
    """The appointment a draft would become, so collisions can be checked first."""

    return Appointment(
        id=identifier,
        facility_id=draft.facility_id,
        door_id=draft.door_id,
        carrier_id=draft.carrier_id,
        shipment_id=draft.shipment_id,
        kind=draft.kind,
        window_start=draft.window.start,
        window_end=draft.window.end,
        status="requested",
        created_at=moment,
        updated_at=moment,
    )


def refuse_door_collisions(database: Database, proposed: Appointment) -> None:
    """Refuse a window that would double-book the door it asks for."""

    if proposed.door_id is None:
        return
    others = repositories.appointments.live_on_door(
        database, proposed.door_id, proposed.window_start, proposed.window_end
    )
    collisions = overlapping_doors(proposed, others)
    if collisions:
        raise ConflictError(
            f"door is already booked by appointment {collisions[0].id} in that window",
        )


def refuse_carrier_collisions(database: Database, proposed: Appointment) -> None:
    """Refuse a window where the carrier is already booked at that facility."""

    others = repositories.appointments.live_for_carrier(
        database,
        proposed.facility_id,
        proposed.carrier_id,
        proposed.window_start,
        proposed.window_end,
    )
    collisions = overlapping_carrier_bookings(proposed, others)
    if collisions:
        raise ConflictError(
            f"carrier already has appointment {collisions[0].id} in that window",
        )
