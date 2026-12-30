"""The one place a service writes an audit entry.

Every use case that changes something leaves a trail entry. The call was spelled
out in full in each service, which is the kind of repetition that drifts: one
copy gains a field the others do not. This wraps it once.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.audit import draft_audit
from bayline.store import repositories
from bayline.store.db import Database


def record(
    database: Database,
    *,
    actor: object,
    action: str,
    entity_type: str,
    entity_id: str,
    detail: dict[str, object],
    occurred_at: datetime,
) -> None:
    """Write one audit entry for a change that has just been made."""

    repositories.audit.append(
        database,
        draft_audit(
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail,
        ),
        occurred_at=occurred_at,
    )
