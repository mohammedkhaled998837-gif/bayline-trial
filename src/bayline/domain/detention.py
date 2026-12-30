"""Detention charging: turning dwell time into billable money.

The rule the product implements, stated once here and pinned by tests:

* free time is measured from arrival and is never billed;
* each contract tier takes over at its own threshold, measured from arrival;
* inside a band the billable time is charged in whole increments, so a trailer
  that runs one minute into an increment pays for that whole increment;
* the total is capped by the contract's maximum when one is set.

Rounding is deliberately per band rather than at the end: it matches how the
increment appears on the invoice, and a reviewer can add the printed lines up
and get the total.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from bayline.domain.contracts import Contract, ContractTier
from bayline.errors import validation_failure

MAX_DWELL_MINUTES = 60 * 24 * 365
DETENTION_LINE = "detention"
CAP_LINE = "cap"


@dataclass(frozen=True, slots=True)
class ChargeLine:
    """One line of a detention charge: a billed band, or the contract's cap.

    A capped charge keeps its bands and carries the difference as its own line,
    so the printed lines still add up to the total the carrier is asked for.
    """

    starts_after_minutes: int
    ends_after_minutes: int
    minutes: int
    increments: int
    rate_cents: int
    amount_cents: int
    kind: str = DETENTION_LINE


@dataclass(frozen=True, slots=True)
class ChargeBreakdown:
    """The full detention charge for one trailer visit."""

    dwell_minutes: int
    free_minutes: int
    billable_minutes: int
    lines: tuple[ChargeLine, ...]
    total_cents: int
    capped: bool

    @property
    def is_billable(self) -> bool:
        """Report whether any money is owed at all."""

        return self.total_cents > 0


def charge_for(contract: Contract, *, dwell_minutes: int) -> ChargeBreakdown:
    """Price one visit under a contract's own terms.

    Billing a finished visit, showing what a trailer is still accruing, and
    quoting a visit that has not happened all come through here, so the three
    cannot pick different terms and disagree about the same trailer.
    """

    return compute_detention(
        dwell_minutes=dwell_minutes,
        free_minutes=contract.free_minutes,
        increment_minutes=contract.per_diem_increment_minutes,
        base_rate_cents=contract.per_diem_rate_cents,
        tiers=contract.tiers,
        cap_cents=contract.max_per_diem_cents,
    )


def compute_detention(
    *,
    dwell_minutes: int,
    free_minutes: int,
    increment_minutes: int,
    base_rate_cents: int,
    tiers: tuple[ContractTier, ...] = (),
    cap_cents: int | None = None,
) -> ChargeBreakdown:
    """Price one trailer visit from its dwell time and the contract terms."""

    _refuse_unbillable(
        dwell_minutes=dwell_minutes,
        free_minutes=free_minutes,
        increment_minutes=increment_minutes,
        base_rate_cents=base_rate_cents,
        cap_cents=cap_cents,
    )
    billable = max(0, dwell_minutes - free_minutes)
    if billable == 0:
        return ChargeBreakdown(
            dwell_minutes=dwell_minutes,
            free_minutes=free_minutes,
            billable_minutes=0,
            lines=(),
            total_cents=0,
            capped=False,
        )

    lines = _band_lines(
        dwell_minutes=dwell_minutes,
        free_minutes=free_minutes,
        increment_minutes=increment_minutes,
        base_rate_cents=base_rate_cents,
        tiers=tiers,
    )

    total = sum(line.amount_cents for line in lines)
    capped = cap_cents is not None and total > cap_cents
    if capped and cap_cents is not None:
        lines.append(
            ChargeLine(
                starts_after_minutes=dwell_minutes,
                ends_after_minutes=dwell_minutes,
                minutes=0,
                increments=0,
                rate_cents=0,
                amount_cents=cap_cents - total,
                kind=CAP_LINE,
            )
        )
        total = cap_cents
    return ChargeBreakdown(
        dwell_minutes=dwell_minutes,
        free_minutes=free_minutes,
        billable_minutes=billable,
        lines=tuple(lines),
        total_cents=total,
        capped=capped,
    )


def _refuse_unbillable(
    *,
    dwell_minutes: int,
    free_minutes: int,
    increment_minutes: int,
    base_rate_cents: int,
    cap_cents: int | None,
) -> None:
    """Refuse terms that cannot be priced, naming the field that is wrong."""

    for field, value in (
        ("dwell_minutes", dwell_minutes),
        ("free_minutes", free_minutes),
        ("increment_minutes", increment_minutes),
        ("base_rate_cents", base_rate_cents),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise validation_failure(field, "must be an integer")
        if value < 0:
            raise validation_failure(field, "must not be negative")
    if increment_minutes == 0:
        raise validation_failure("increment_minutes", "must be at least 1")
    if dwell_minutes > MAX_DWELL_MINUTES:
        raise validation_failure("dwell_minutes", "is longer than a year and cannot be billed")
    if cap_cents is not None and cap_cents < 0:
        raise validation_failure("cap_cents", "must not be negative")


def _band_lines(
    *,
    dwell_minutes: int,
    free_minutes: int,
    increment_minutes: int,
    base_rate_cents: int,
    tiers: tuple[ContractTier, ...],
) -> list[ChargeLine]:
    """One line per band of the stay, from the free time to departure."""

    boundaries = [free_minutes]
    for tier in tiers:
        if free_minutes < tier.after_minutes < dwell_minutes:
            boundaries.append(tier.after_minutes)
    boundaries.append(dwell_minutes)

    lines: list[ChargeLine] = []
    for start, end in pairwise(boundaries):
        minutes = end - start
        if minutes <= 0:
            continue
        rate = _rate_at(start, base_rate_cents, tiers)
        increments = -(-minutes // increment_minutes)
        lines.append(
            ChargeLine(
                starts_after_minutes=start,
                ends_after_minutes=end,
                minutes=minutes,
                increments=increments,
                rate_cents=rate,
                amount_cents=increments * rate,
            )
        )
    return lines


def _rate_at(offset_minutes: int, base_rate_cents: int, tiers: tuple[ContractTier, ...]) -> int:
    """The rate that governs a band starting at ``offset_minutes`` after arrival."""

    rate = base_rate_cents
    for tier in tiers:
        if offset_minutes >= tier.after_minutes:
            rate = tier.rate_cents
    return rate
