"""Shipments: the freight an appointment is bringing in or taking out."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from bayline.domain.validation import optional_text, require_choice, require_int, require_text
from bayline.errors import TransitionError

SHIPMENT_DIRECTIONS = ("inbound", "outbound")
SHIPMENT_STATUSES = ("planned", "in_transit", "at_dock", "closed", "cancelled")
SHIPMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("in_transit", "cancelled"),
    "in_transit": ("at_dock", "cancelled"),
    "at_dock": ("closed",),
    "closed": (),
    "cancelled": (),
}
MAX_PIECES = 100_000
MAX_WEIGHT_LB = 1_000_000


@dataclass(frozen=True, slots=True)
class Shipment:
    """One trailer load moving through a facility."""

    id: str
    facility_id: str
    carrier_id: str
    reference: str
    direction: str
    trailer_number: str
    seal_number: str | None
    pieces: int
    weight_lb: int
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class ShipmentDraft:
    """Validated values for a shipment that does not exist yet."""

    facility_id: str
    carrier_id: str
    reference: str
    direction: str
    trailer_number: str
    seal_number: str | None
    pieces: int
    weight_lb: int


def draft_shipment(
    *,
    facility_id: str,
    carrier_id: str,
    reference: object,
    direction: object,
    trailer_number: object,
    seal_number: object = None,
    pieces: object = 0,
    weight_lb: object = 0,
) -> ShipmentDraft:
    """Validate operator input for a new shipment."""

    return ShipmentDraft(
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference=require_text(reference, "reference", max_length=40).upper(),
        direction=require_choice(direction, "direction", SHIPMENT_DIRECTIONS),
        trailer_number=require_text(trailer_number, "trailer_number", max_length=20).upper(),
        seal_number=optional_text(seal_number, "seal_number", max_length=20),
        pieces=require_int(pieces, "pieces", minimum=0, maximum=MAX_PIECES),
        weight_lb=require_int(weight_lb, "weight_lb", minimum=0, maximum=MAX_WEIGHT_LB),
    )


def can_transition(status: str, target: str) -> bool:
    """Report whether the shipment state machine allows the move."""

    return target in SHIPMENT_TRANSITIONS.get(status, ())


def transition(shipment: Shipment, target: str, *, moment: datetime) -> Shipment:
    """Move a shipment along its lifecycle or refuse loudly."""

    if not can_transition(shipment.status, target):
        allowed = SHIPMENT_TRANSITIONS.get(shipment.status, ())
        expected = ", ".join(allowed) if allowed else "nothing (the status is final)"
        raise TransitionError(
            f"shipment {shipment.reference} is {shipment.status} and can move to {expected}, "
            f"not {target}",
        )
    return replace(shipment, status=target, updated_at=moment)
