"""Shipment use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.appointments import Appointment
from bayline.domain.shipments import Shipment, draft_shipment, transition
from bayline.errors import ConflictError, validation_failure
from bayline.services import accounts
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.services.labels import facility_and_carrier_codes
from bayline.store import repositories
from bayline.store.db import Database


def create_shipment(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    reference: object,
    direction: object,
    trailer_number: object,
    seal_number: object = None,
    pieces: object = 0,
    weight_lb: object = 0,
    actor: object,
    moment: datetime | None = None,
) -> Shipment:
    """Register a shipment, refusing a reference already used at the facility."""

    draft = draft_shipment(
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference=reference,
        direction=direction,
        trailer_number=trailer_number,
        seal_number=seal_number,
        pieces=pieces,
        weight_lb=weight_lb,
    )
    occurred_at = moment or utc_now()
    with database.transaction():
        repositories.facilities.get(database, facility_id)
        accounts.require_active_carrier(database, carrier_id, action="bring a shipment to the dock")
        existing = repositories.shipments.find_by_reference(database, facility_id, draft.reference)
        if existing is not None:
            raise ConflictError(
                f"shipment reference {draft.reference} is already used by {existing.id}",
            )
        shipment = repositories.shipments.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="shipment.create",
            entity_type="shipment",
            entity_id=shipment.id,
            detail={
                "facility_id": shipment.facility_id,
                "carrier_id": shipment.carrier_id,
                "reference": shipment.reference,
                "direction": shipment.direction,
                "pieces": shipment.pieces,
                "weight_lb": shipment.weight_lb,
            },
            occurred_at=occurred_at,
        )
    return shipment


def advance_shipment(
    database: Database,
    shipment_id: str,
    *,
    status: object,
    actor: object,
    moment: datetime | None = None,
) -> Shipment:
    """Move a shipment along its lifecycle."""

    if not isinstance(status, str):
        raise validation_failure("status", "must be a string")
    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.shipments.get(database, shipment_id)
        moved = transition(current, status, moment=occurred_at)
        saved = repositories.shipments.save(database, moved, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="shipment.status",
            entity_type="shipment",
            entity_id=saved.id,
            detail={"before": current.status, "after": saved.status},
            occurred_at=occurred_at,
        )
    return saved


@dataclass(frozen=True, slots=True)
class ShipmentView:
    """A shipment with the codes an operator reads and what is booked for it."""

    shipment: Shipment
    facility_code: str
    carrier_code: str
    appointments: list[Appointment]


def shipment_view(database: Database, shipment_id: str) -> ShipmentView:
    """One shipment, its site and carrier codes, and the bookings against it."""

    shipment = repositories.shipments.get(database, shipment_id)
    facility_code, carrier_code = facility_and_carrier_codes(
        database, facility_id=shipment.facility_id, carrier_id=shipment.carrier_id
    )
    return ShipmentView(
        shipment=shipment,
        facility_code=facility_code,
        carrier_code=carrier_code,
        appointments=repositories.appointments.list_for_shipment(database, shipment_id),
    )


def list_shipments(
    database: Database, facility_id: str, *, status: str | None = None
) -> list[Shipment]:
    """Shipments at a facility."""

    return repositories.shipments.list_for_facility(database, facility_id, status=status)
