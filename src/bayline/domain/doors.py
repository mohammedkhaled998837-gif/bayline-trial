"""Doors: the dock, yard and gate positions an appointment can occupy.

A door belongs to exactly one facility and is identified there by a short code
that operators paint on the wall. Its kind decides what may be scheduled on it:
dock doors take trailers for loading, yard positions hold dropped trailers and
gate positions record check-in lanes.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from bayline.domain.validation import require_choice, require_code, require_int
from bayline.errors import validation_failure

DOOR_KINDS = ("dock", "yard", "gate")
DOOR_STATUSES = ("active", "out_of_service")
MIN_TRAILER_FT = 20
MAX_TRAILER_FT = 60


@dataclass(frozen=True, slots=True)
class Door:
    """One schedulable position at a facility."""

    id: str
    facility_id: str
    code: str
    kind: str
    trailer_limit_ft: int
    hazmat_allowed: bool
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DoorDraft:
    """Validated values for a door that does not exist yet."""

    facility_id: str
    code: str
    kind: str
    trailer_limit_ft: int
    hazmat_allowed: bool


def draft_door(
    *,
    facility_id: object,
    code: object,
    kind: object,
    trailer_limit_ft: object,
    hazmat_allowed: object = False,
) -> DoorDraft:
    """Validate operator input for a new door."""

    if not isinstance(hazmat_allowed, bool):
        raise validation_failure("hazmat_allowed", "must be true or false")
    return DoorDraft(
        facility_id=str(facility_id).strip(),
        code=require_code(code),
        kind=require_choice(kind, "kind", DOOR_KINDS),
        trailer_limit_ft=require_int(
            trailer_limit_ft, "trailer_limit_ft", minimum=MIN_TRAILER_FT, maximum=MAX_TRAILER_FT
        ),
        hazmat_allowed=hazmat_allowed,
    )


def take_out_of_service(door: Door) -> Door:
    """Mark a door unavailable for new appointments."""

    return replace(door, status="out_of_service")


def return_to_service(door: Door) -> Door:
    """Mark a door available again."""

    return replace(door, status="active")
