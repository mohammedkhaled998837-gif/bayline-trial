"""Facility use cases."""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.facilities import Facility, draft_facility, rename_facility, reschedule_timezone
from bayline.errors import ConflictError
from bayline.services.audit import record as record_audit
from bayline.store import repositories
from bayline.store.db import Database


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def create_facility(
    database: Database,
    *,
    code: object,
    name: object,
    timezone_name: object,
    actor: object,
    moment: datetime | None = None,
) -> Facility:
    """Register a facility, refusing a code that is already taken."""

    draft = draft_facility(code=code, name=name, timezone=timezone_name)
    occurred_at = moment or _now()
    with database.transaction():
        existing = repositories.facilities.find_by_code(database, draft.code)
        if existing is not None:
            raise ConflictError(f"facility code {draft.code} is already used by {existing.id}")
        facility = repositories.facilities.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="facility.create",
            entity_type="facility",
            entity_id=facility.id,
            detail={
                "code": facility.code,
                "name": facility.name,
                "timezone": facility.timezone,
            },
            occurred_at=occurred_at,
        )
    return facility


def update_facility(
    database: Database,
    facility_id: str,
    *,
    name: object,
    timezone_name: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Facility:
    """Rename a facility or change the time zone its wall clocks are shown in."""

    occurred_at = moment or _now()
    with database.transaction():
        current = repositories.facilities.get(database, facility_id)
        renamed = rename_facility(current, name)
        if timezone_name is not None:
            renamed = reschedule_timezone(renamed, timezone_name)
        saved = repositories.facilities.save(database, renamed, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="facility.update",
            entity_type="facility",
            entity_id=saved.id,
            detail={
                "before": {"name": current.name, "timezone": current.timezone},
                "after": {"name": saved.name, "timezone": saved.timezone},
            },
            occurred_at=occurred_at,
        )
    return saved


def list_facilities(database: Database) -> list[Facility]:
    """Every registered facility."""

    return repositories.facilities.list_all(database)
