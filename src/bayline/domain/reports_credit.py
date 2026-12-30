"""What each carrier is allowed to owe, and how close it is to the limit.

The credit limit is one decision per account, so the reading that goes with it is one row per
carrier: the limit, what is owed across every yard, and the room left. A carrier with no limit
has no room to report - a caller that printed a number there would invent a ceiling the site
never set - and a carrier already over its limit is named whether or not it has room.
"""

from __future__ import annotations

from dataclasses import dataclass

from bayline.domain.carriers import Carrier, credit_room


@dataclass(frozen=True, slots=True)
class CarrierCredit:
    """One carrier's limit and the money it is measured against."""

    carrier_id: str
    code: str
    limit_cents: int
    outstanding_cents: int

    @property
    def room_cents(self) -> int | None:
        """How much more the site will bill, or ``None`` when no limit was set."""

        return credit_room(self.limit_cents, self.outstanding_cents)

    @property
    def over(self) -> bool:
        """Whether the carrier already owes more than the site agreed to carry."""

        room = self.room_cents
        return room is not None and room < 0


def credit_rows(carriers: list[tuple[Carrier, int]]) -> list[CarrierCredit]:
    """The rows for the report, the accounts closest to their limit first.

    A carrier with no limit is still a row when it owes something: the site wants to see the
    balance that has no ceiling on it beside the ones that do. The order puts the over-limit
    accounts first, then the ones nearest their ceiling, then the rest by what they owe.
    """

    rows = [
        CarrierCredit(
            carrier_id=carrier.id,
            code=carrier.code,
            limit_cents=carrier.credit_limit_cents,
            outstanding_cents=owed,
        )
        for carrier, owed in carriers
        if carrier.credit_limit_cents > 0 or owed > 0
    ]
    return sorted(
        rows,
        key=lambda row: (
            0 if row.over else 1,
            row.room_cents if row.room_cents is not None else -1,
            -row.outstanding_cents,
            row.code,
        ),
    )
