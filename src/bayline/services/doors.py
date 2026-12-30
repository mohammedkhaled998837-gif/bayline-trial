"""Door use cases."""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.doors import Door, draft_door, return_to_service, take_out_of_service
from bayline.errors import ConflictError, validation_failure
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def create_door(
    database: Database,
    *,
    facility_id: str,
    code: object,
    kind: object,
    trailer_limit_ft: object,
    hazmat_allowed: object = False,
    actor: object,
    moment: datetime | None = None,
) -> Door:
    """Register a door at a facility, refusing a duplicate code there."""

    draft = draft_door(
        facility_id=facility_id,
        code=code,
        kind=kind,
        trailer_limit_ft=trailer_limit_ft,
        hazmat_allowed=hazmat_allowed,
    )
    occurred_at = moment or utc_now()
    with database.transaction():
        repositories.facilities.get(database, facility_id)
        existing = repositories.doors.find_by_code(database, facility_id, draft.code)
        if existing is not None:
            raise ConflictError(f"door code {draft.code} is already used by {existing.id}")
        door = repositories.doors.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="door.create",
            entity_type="door",
            entity_id=door.id,
            detail={
                "facility_id": door.facility_id,
                "code": door.code,
                "kind": door.kind,
                "trailer_limit_ft": door.trailer_limit_ft,
                "hazmat_allowed": door.hazmat_allowed,
            },
            occurred_at=occurred_at,
        )
    return door


def change_door_status(
    database: Database,
    door_id: str,
    *,
    status: object,
    actor: object,
    moment: datetime | None = None,
) -> Door:
    """Take a door out of service or return it to service."""

    if status not in ("active", "out_of_service"):
        raise validation_failure("status", "must be active or out_of_service")
    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.doors.get(database, door_id)
        if current.status == status:
            return current
        if status == "out_of_service":
            _refuse_while_booked(database, current, occurred_at)
            _refuse_while_standing_weekly(database, current)
        changed = return_to_service(current) if status == "active" else take_out_of_service(current)
        saved = repositories.doors.save(database, changed, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="door.status",
            entity_type="door",
            entity_id=saved.id,
            detail={"before": current.status, "after": saved.status},
            occurred_at=occurred_at,
        )
    return saved


def _refuse_while_booked(database: Database, door: Door, moment: datetime) -> None:
    """A door that still has trailers booked on it cannot go into maintenance.

    Taking the position out of service under a live booking leaves a carrier with a
    window nobody can keep, and the office finds out when the truck is at the gate.
    The bookings are named instead, so the door goes down after they are moved.
    """

    horizon = datetime(9999, 1, 1, tzinfo=timezone.utc)
    booked = repositories.appointments.live_on_door(database, door.id, moment, horizon)
    if not booked:
        return
    first = booked[0]
    raise ConflictError(
        f"door {door.code} still has {len(booked)} live booking(s) on it, the first opening "
        f"{first.window_start.isoformat()}; reschedule them before taking it out of service",
    )


def _refuse_while_standing_weekly(database: Database, door: Door) -> None:
    """A door a standing weekly booking points at cannot go into maintenance.

    The template keeps asking for that door every week; with the door out of service every
    one of those bookings is refused, and the carrier finds out week by week. The template is
    retired or moved first, then the door goes down.
    """

    standing = [
        template
        for template in repositories.templates.list_for_facility(database, door.facility_id)
        if template.door_id == door.id and template.is_active
    ]
    if not standing:
        return
    raise ConflictError(
        f"door {door.code} is the target of {len(standing)} standing booking(s); "
        "retire or move them before taking it out of service",
    )


def list_doors(database: Database, facility_id: str) -> list[Door]:
    """Every door at a facility."""

    return repositories.doors.list_for_facility(database, facility_id)
