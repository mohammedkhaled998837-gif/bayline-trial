"""The no-show sweep: what happens to a confirmed appointment nobody arrived for.

Kept apart from the booking path because it is a scheduled job rather than a
command an operator runs: it reads the clock, decides which confirmed windows
have passed without an arrival, and moves them.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.appointments import Appointment, transition
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


def sweep_no_shows(
    database: Database,
    facility_id: str,
    *,
    as_of: datetime,
    actor: object,
    moment: datetime | None = None,
    dry_run: bool = False,
) -> list[Appointment]:
    """Mark confirmed appointments whose window ended without an arrival.

    Only appointments with no arrival event are touched, so a trailer that
    checked in late is never turned into a no-show. With ``dry_run`` the
    candidates are returned and nothing is written.
    """

    occurred_at = moment or utc_now()
    repositories.facilities.get(database, facility_id)
    candidates = repositories.appointments.list_overdue_confirmed(
        database, facility_id, before=as_of
    )
    if dry_run or not candidates:
        return candidates
    marked: list[Appointment] = []
    for candidate in candidates:
        with database.transaction():
            current = repositories.appointments.get(database, candidate.id)
            if current.status != "confirmed":
                continue
            moved = transition(current, "no_show", moment=occurred_at)
            saved = repositories.appointments.save(database, moved, moment=occurred_at)
            record_status_change(
                database,
                saved,
                current.status,
                actor=actor,
                occurred_at=occurred_at,
                reason="sweep",
            )
            marked.append(saved)
    return marked


def record_status_change(
    database: Database,
    appointment: Appointment,
    before: str,
    *,
    actor: object,
    occurred_at: datetime,
    reason: str | None = None,
) -> None:
    """Write the audit entry a status move leaves behind."""

    detail: dict[str, object] = {"before": before, "after": appointment.status}
    if reason is not None:
        detail["reason"] = reason
    record_audit(
        database,
        actor=actor,
        action="appointment.status",
        entity_type="appointment",
        entity_id=appointment.id,
        detail=detail,
        occurred_at=occurred_at,
    )
