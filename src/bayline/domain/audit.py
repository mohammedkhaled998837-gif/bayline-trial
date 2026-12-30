"""The audit trail every mutation must leave behind.

The actor is attribution, not authentication: Bayline runs on an operator's
workstation and does not verify who typed the name. Requiring it to be present
and non-blank still makes the trail complete and reviewable.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from bayline.domain.validation import require_text


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One recorded mutation."""

    sequence: int
    occurred_at: datetime
    actor: str
    action: str
    entity_type: str
    entity_id: str
    detail: dict[str, object]


@dataclass(frozen=True, slots=True)
class AuditDraft:
    """A validated mutation record waiting to be stored."""

    actor: str
    action: str
    entity_type: str
    entity_id: str
    detail: dict[str, object]

    def detail_json(self) -> str:
        """The detail as compact JSON, so equal details compare equal."""

        return json.dumps(self.detail, sort_keys=True, separators=(",", ":"))


def draft_audit(
    *,
    actor: object,
    action: object,
    entity_type: object,
    entity_id: object,
    detail: dict[str, object] | None = None,
) -> AuditDraft:
    """Validate an audit record; the actor may never be blank."""

    return AuditDraft(
        actor=require_text(actor, "actor", max_length=120),
        action=require_text(action, "action", max_length=60),
        entity_type=require_text(entity_type, "entity_type", max_length=40),
        entity_id=require_text(entity_id, "entity_id", max_length=64),
        detail=dict(detail or {}),
    )
