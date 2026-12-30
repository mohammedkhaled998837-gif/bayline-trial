"""Recurring booking use cases: create, retire and materialise a week.

Materialising is deliberately the boring part: each template becomes a call to
the same booking use case an operator would use by hand, so opening hours, door
fit, carrier status and double booking all refuse the same way. A week is never
half-applied silently — every template is attempted and the caller is told which
ones landed and which were refused, with the refusal's own message.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bayline.domain.closures import describe
from bayline.domain.templates import Template, TemplateDraft, draft_template, retire, week_dates
from bayline.errors import BaylineError, ConflictError
from bayline.services.appointments import create_appointment
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database


@dataclass(frozen=True, slots=True)
class Materialised:
    """One template's outcome for one day of the week."""

    template_id: str
    day: date
    appointment_id: str | None
    refused_because: str | None
    skipped_because: str | None = None

    @property
    def booked(self) -> bool:
        """Report whether the day produced a booking."""

        return self.appointment_id is not None

    @property
    def skipped(self) -> bool:
        """Report whether the day was passed over because the site was shut.

        A closure is not a refusal: the template did nothing wrong and nothing
        about it needs fixing, so a weekly run does not count a holiday against
        it.
        """

        return self.skipped_because is not None


def create_template(
    database: Database,
    *,
    facility_id: object,
    carrier_id: object,
    kind: object,
    weekday: object,
    start_minute: object,
    duration_minutes: object,
    door_id: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Template:
    """Register a standing weekly booking after checking it points somewhere real."""

    draft = draft_template(
        facility_id=facility_id,
        carrier_id=carrier_id,
        door_id=door_id,
        kind=kind,
        weekday=weekday,
        start_minute=start_minute,
        duration_minutes=duration_minutes,
    )
    occurred_at = moment or utc_now()
    with database.transaction():
        repositories.facilities.get(database, draft.facility_id)
        repositories.carriers.get(database, draft.carrier_id)
        _check_door(database, draft)
        saved = repositories.templates.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="template.create",
            entity_type="template",
            entity_id=saved.id,
            detail={
                "weekday": saved.weekday,
                "start_minute": saved.start_minute,
                "duration_minutes": saved.duration_minutes,
                "kind": saved.kind,
            },
            occurred_at=occurred_at,
        )
    return saved


def list_templates(
    database: Database, facility_id: str, *, status: str | None = None
) -> list[Template]:
    """Every template at one facility."""

    repositories.facilities.get(database, facility_id)
    return repositories.templates.list_for_facility(database, facility_id, status=status)


def retire_template(
    database: Database, template_id: str, *, actor: object, moment: datetime | None = None
) -> Template:
    """Stop a template producing bookings; what it already produced stays."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.templates.get(database, template_id)
        retired = retire(current, moment=occurred_at)
        saved = repositories.templates.save(database, retired, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="template.retire",
            entity_type="template",
            entity_id=saved.id,
            detail={"weekday": saved.weekday, "start_minute": saved.start_minute},
            occurred_at=occurred_at,
        )
    return saved


def materialise_week(
    database: Database,
    facility_id: str,
    *,
    week_start: date,
    actor: object,
    moment: datetime | None = None,
) -> list[Materialised]:
    """Turn every active template into appointments for one week.

    A template that is refused on one day does not stop the others: the refusal
    is recorded against that day and the week carries on.
    """

    facility = repositories.facilities.get(database, facility_id)
    occurred_at = moment or utc_now()
    templates = repositories.templates.list_for_facility(database, facility_id, status="active")
    closed = {
        closure.day: closure
        for closure in repositories.closures.list_for_facility(
            database, facility_id, start=week_start, end=week_start + timedelta(days=6)
        )
    }
    results: list[Materialised] = []
    for template in templates:
        for day in week_dates(week_start):
            if day.isoweekday() != template.weekday:
                continue
            start, end = template.window_on(day, facility.timezone)
            closure = closed.get(day)
            if closure is not None:
                results.append(_skipped(template, day, f"closed: {describe(closure)}"))
                continue
            if end <= occurred_at:
                results.append(_refused(template, day, "window: is entirely in the past"))
                continue
            try:
                appointment = create_appointment(
                    database,
                    facility_id=facility_id,
                    carrier_id=template.carrier_id,
                    kind=template.kind,
                    window_start=start,
                    window_end=end,
                    door_id=template.door_id,
                    actor=actor,
                    moment=occurred_at,
                )
            except BaylineError as error:
                results.append(_refused(template, day, f"{error.code}: {error.message}"))
                continue
            results.append(
                Materialised(
                    template_id=template.id,
                    day=day,
                    appointment_id=appointment.id,
                    refused_because=None,
                )
            )
    return results


def _refused(template: Template, day: date, reason: str) -> Materialised:
    """A day the template could not be booked on, with the reason it gave."""

    return Materialised(
        template_id=template.id,
        day=day,
        appointment_id=None,
        refused_because=reason,
    )


def _skipped(template: Template, day: date, reason: str) -> Materialised:
    """A day passed over because the site was shut, which is nobody's fault."""

    return Materialised(
        template_id=template.id,
        day=day,
        appointment_id=None,
        refused_because=None,
        skipped_because=reason,
    )


def _check_door(database: Database, draft: TemplateDraft) -> None:
    if draft.door_id is None:
        return
    door = repositories.doors.get(database, draft.door_id)
    if door.facility_id != draft.facility_id:
        raise ConflictError(f"door {door.code} belongs to a different facility")
