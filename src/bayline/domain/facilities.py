"""Facilities: the physical site every other record belongs to."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from bayline.domain.validation import require_code, require_text, require_timezone


@dataclass(frozen=True, slots=True)
class Facility:
    """One warehouse or cross-dock site."""

    id: str
    code: str
    name: str
    timezone: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class FacilityDraft:
    """Validated values for a facility that does not exist yet."""

    code: str
    name: str
    timezone: str


def draft_facility(*, code: object, name: object, timezone: object) -> FacilityDraft:
    """Validate operator input for a new facility."""

    return FacilityDraft(
        code=require_code(code),
        name=require_text(name, "name", max_length=80),
        timezone=require_timezone(timezone),
    )


def rename_facility(facility: Facility, name: object) -> Facility:
    """Return a copy of ``facility`` carrying a validated new name."""

    return replace(facility, name=require_text(name, "name", max_length=80))


def reschedule_timezone(facility: Facility, timezone: object) -> Facility:
    """Return a copy of ``facility`` carrying a validated new time zone."""

    return replace(facility, timezone=require_timezone(timezone))
