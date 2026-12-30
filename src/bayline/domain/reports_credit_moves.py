"""The credit reading over time: whose ceiling moved, and which way.

The credit report answers what every account may owe today. This answers what the site
decided about those ceilings in a window: the accounts it tightened, the ones it opened up,
and the ones it stopped extending credit to at all. A credit review reads the decisions, not
the balances.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.carrier_limits import LimitChange


@dataclass(frozen=True, slots=True)
class CreditMoveRow:
    """One decision about one account's ceiling, as the report prints it."""

    carrier_id: str
    code: str
    direction: str
    previous_cents: int
    new_cents: int
    changed_at: datetime
    owed_cents: int | None = None

    @property
    def already_over(self) -> bool:
        """Whether the account was past its new ceiling when the decision was taken."""

        return self.owed_cents is not None and self.owed_cents > self.new_cents > 0

    @property
    def delta_cents(self) -> int:
        """How much room the decision added (positive) or took away (negative)."""

        return self.new_cents - self.previous_cents

    @property
    def tightened(self) -> bool:
        """Whether the site ended up allowing the account less than before."""

        return self.direction in ("lowered", "removed")


def move_rows(
    changes: list[tuple[LimitChange, str]], *, carrier_id: str | None = None
) -> list[CreditMoveRow]:
    """The moves as report rows, newest first, narrowed to one account when asked.

    The order is the decision order: a review reads the most recent decision first, and two
    decisions taken in the same instant keep the order they were written in.
    """

    rows = [
        (
            position,
            CreditMoveRow(
                carrier_id=change.carrier_id,
                code=code,
                direction=change.direction,
                previous_cents=change.previous_cents,
                new_cents=change.new_cents,
                changed_at=change.changed_at,
                owed_cents=change.owed_cents,
            ),
        )
        for position, (change, code) in enumerate(changes)
        if carrier_id is None or change.carrier_id == carrier_id
    ]
    # The input arrives oldest first, so the position breaks a tie the way the decisions were
    # taken: two changes in the same instant are not the same decision, and the later one wins.
    rows.sort(key=lambda pair: (pair[1].changed_at, pair[0]), reverse=True)
    return [row for _position, row in rows]


def tightened_count(rows: list[CreditMoveRow]) -> int:
    """How many of the decisions took room away from an account."""

    return sum(1 for row in rows if row.tightened)
