"""Carrier contracts: free time, per-diem rate and escalation tiers.

A contract is the commercial agreement between one facility and one carrier for
a half-open effective range ``[from, to)``. Two contracts for the same pair may
never overlap while both are live, because detention would then have two legal
answers for the same trailer.

Tiers escalate the rate once a trailer has been on site past a threshold: the
first tier's ``after_minutes`` is measured from arrival, not from the end of
free time, so an operator can read the table straight off the signed contract.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from bayline.domain.validation import require_code, require_int
from bayline.errors import validation_failure

CONTRACT_STATUSES = ("draft", "active", "expired", "void")
LIVE_STATUSES = ("draft", "active")
MAX_FREE_MINUTES = 60 * 24 * 30


@dataclass(frozen=True, slots=True)
class ContractTier:
    """A rate that applies once the trailer has been on site past a threshold."""

    after_minutes: int
    rate_cents: int


@dataclass(frozen=True, slots=True)
class Contract:
    """One carrier's detention terms at one facility."""

    id: str
    facility_id: str
    carrier_id: str
    code: str
    effective_from: datetime
    effective_to: datetime | None
    free_minutes: int
    per_diem_rate_cents: int
    per_diem_increment_minutes: int
    max_per_diem_cents: int | None
    status: str
    created_at: datetime
    updated_at: datetime
    tiers: tuple[ContractTier, ...] = ()

    def covers(self, moment: datetime) -> bool:
        """Report whether this contract's effective range contains ``moment``."""

        if moment < self.effective_from:
            return False
        return self.effective_to is None or moment < self.effective_to

    def overlaps(self, other: Contract) -> bool:
        """Report whether two contracts share any instant."""

        if self.facility_id != other.facility_id or self.carrier_id != other.carrier_id:
            return False
        if not _live(self) or not _live(other):
            return False
        return _ranges_overlap(
            self.effective_from, self.effective_to, other.effective_from, other.effective_to
        )


def standing(contract: Contract, moment: datetime) -> str:
    """Where a contract stands at ``moment``, in the words the desk uses.

    A contract that was never activated answers with its status, because "draft"
    is the useful fact; an active one is placed against the clock, since a rate
    sheet that has not started yet and one that ran out both bill nothing.
    """

    if contract.status != "active":
        return contract.status
    if moment < contract.effective_from:
        return "not yet"
    if contract.effective_to is not None and moment >= contract.effective_to:
        return "ended"
    return "in effect"


@dataclass(frozen=True, slots=True)
class ContractDraft:
    """Validated values for a contract that does not exist yet."""

    facility_id: str
    carrier_id: str
    code: str
    effective_from: datetime
    effective_to: datetime | None
    free_minutes: int
    per_diem_rate_cents: int
    per_diem_increment_minutes: int
    max_per_diem_cents: int | None
    tiers: tuple[ContractTier, ...]


def _live(contract: Contract) -> bool:
    return contract.status in LIVE_STATUSES


def _ranges_overlap(
    first_from: datetime,
    first_to: datetime | None,
    second_from: datetime,
    second_to: datetime | None,
) -> bool:
    first_end = first_to
    second_end = second_to
    if first_end is not None and first_end <= second_from:
        return False
    return not (second_end is not None and second_end <= first_from)


def draft_contract(
    *,
    facility_id: str,
    carrier_id: str,
    code: object,
    effective_from: datetime,
    effective_to: datetime | None,
    free_minutes: object,
    per_diem_rate_cents: object,
    per_diem_increment_minutes: object,
    max_per_diem_cents: object = None,
    tiers: tuple[ContractTier, ...] = (),
) -> ContractDraft:
    """Validate the commercial terms of a contract before it is stored."""

    if effective_from.tzinfo is None:
        raise validation_failure("effective_from", "must carry a UTC offset")
    if effective_to is not None:
        if effective_to.tzinfo is None:
            raise validation_failure("effective_to", "must carry a UTC offset")
        if effective_to <= effective_from:
            raise validation_failure("effective_to", "must be after effective_from")
    return ContractDraft(
        facility_id=facility_id,
        carrier_id=carrier_id,
        code=require_code(code),
        effective_from=effective_from,
        effective_to=effective_to,
        free_minutes=require_int(free_minutes, "free_minutes", minimum=0, maximum=MAX_FREE_MINUTES),
        per_diem_rate_cents=require_int(per_diem_rate_cents, "per_diem_rate_cents", minimum=0),
        per_diem_increment_minutes=require_int(
            per_diem_increment_minutes, "per_diem_increment_minutes", minimum=1
        ),
        max_per_diem_cents=(
            None
            if max_per_diem_cents is None
            else require_int(max_per_diem_cents, "max_per_diem_cents", minimum=0)
        ),
        tiers=validate_tiers(tiers),
    )


def validate_tiers(tiers: tuple[ContractTier, ...]) -> tuple[ContractTier, ...]:
    """Require strictly increasing thresholds and non-negative rates."""

    previous = 0
    for position, tier in enumerate(tiers, start=1):
        if not isinstance(tier.after_minutes, int) or isinstance(tier.after_minutes, bool):
            raise validation_failure("tiers", f"tier {position} after_minutes must be an integer")
        if tier.after_minutes <= previous:
            raise validation_failure("tiers", "thresholds must increase from one tier to the next")
        if not isinstance(tier.rate_cents, int) or isinstance(tier.rate_cents, bool):
            raise validation_failure("tiers", f"tier {position} rate_cents must be an integer")
        if tier.rate_cents < 0:
            raise validation_failure("tiers", f"tier {position} rate_cents must not be negative")
        previous = tier.after_minutes
    return tiers


def activate(contract: Contract) -> Contract:
    """Return a copy of a draft contract marked active."""

    return replace(contract, status="active")


def void(contract: Contract) -> Contract:
    """Return a copy marked void; history stays readable."""

    return replace(contract, status="void")
