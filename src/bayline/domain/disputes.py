"""Disputes: a carrier contesting a line on an invoice.

A dispute names the invoice, and optionally the exact line, then moves through
a small lifecycle. Accepting a dispute records a credit; the credit may never
exceed the amount being contested, because a credit larger than the charge
would quietly turn a detention bill into a payment to the carrier.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime

from bayline.domain.validation import require_text
from bayline.errors import TransitionError, validation_failure

DISPUTE_STATUSES = ("open", "accepted", "rejected", "withdrawn")
DISPUTE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("accepted", "rejected", "withdrawn"),
    "accepted": (),
    "rejected": (),
    "withdrawn": (),
}
MAX_REASON_LENGTH = 500


@dataclass(frozen=True, slots=True)
class Dispute:
    """One contested invoice or invoice line."""

    id: str
    invoice_id: str
    invoice_line_id: str | None
    opened_at: datetime
    reason: str
    status: str
    resolved_at: datetime | None
    credit_cents: int | None
    resolution_note: str | None


@dataclass(frozen=True, slots=True)
class DisputeMonth:
    """One month's open objections: how many were raised, what they contest, the oldest."""

    month_start: date
    open_count: int
    contested_cents: int
    oldest_days: int


@dataclass(frozen=True, slots=True)
class CarrierDisputes:
    """One carrier's open objections, added up: how many, how much, and the oldest."""

    carrier_id: str
    name: str
    open_count: int
    contested_cents: int
    oldest_days: int


@dataclass(frozen=True, slots=True)
class DisputeDraft:
    """Validated values for a dispute that does not exist yet."""

    invoice_id: str
    invoice_line_id: str | None
    reason: str


def draft_dispute(*, invoice_id: str, invoice_line_id: str | None, reason: object) -> DisputeDraft:
    """Validate the reason a carrier gave for contesting a charge."""

    return DisputeDraft(
        invoice_id=invoice_id,
        invoice_line_id=invoice_line_id,
        reason=require_text(reason, "reason", max_length=MAX_REASON_LENGTH),
    )


def can_transition(status: str, target: str) -> bool:
    """Report whether the dispute state machine allows the move."""

    return target in DISPUTE_TRANSITIONS.get(status, ())


def transition(dispute: Dispute, target: str, *, moment: datetime) -> Dispute:
    """Move a dispute along its lifecycle or refuse loudly."""

    if not can_transition(dispute.status, target):
        allowed = DISPUTE_TRANSITIONS.get(dispute.status, ())
        expected = ", ".join(allowed) if allowed else "nothing (the status is final)"
        raise TransitionError(
            f"dispute {dispute.id} is {dispute.status} and can move to {expected}, not {target}",
        )
    return replace(dispute, status=target, resolved_at=moment)


def accept(dispute: Dispute, *, credit_cents: int, note: object, moment: datetime) -> Dispute:
    """Accept a dispute and record the credit it earns."""

    if isinstance(credit_cents, bool) or not isinstance(credit_cents, int):
        raise validation_failure("credit_cents", "must be an integer")
    if credit_cents < 0:
        raise validation_failure("credit_cents", "must not be negative")
    note_text = None if note is None else require_text(note, "resolution_note", max_length=500)
    resolved = transition(dispute, "accepted", moment=moment)
    return replace(resolved, credit_cents=credit_cents, resolution_note=note_text)


def reject(dispute: Dispute, *, note: object, moment: datetime) -> Dispute:
    """Reject a dispute, recording why."""

    note_text = None if note is None else require_text(note, "resolution_note", max_length=500)
    resolved = transition(dispute, "rejected", moment=moment)
    return replace(resolved, credit_cents=0, resolution_note=note_text)


def withdraw(dispute: Dispute, *, moment: datetime) -> Dispute:
    """Record that the carrier withdrew the dispute."""

    resolved = transition(dispute, "withdrawn", moment=moment)
    return replace(resolved, credit_cents=0)
