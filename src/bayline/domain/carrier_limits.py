"""The moves a carrier's credit limit has been through.

A limit is one number on the carrier row, and a number on its own cannot say whether the site
tightened an account or loosened it. Each change is kept with the figure it replaced, so the
history answers the question a credit review actually asks: what did we decide, and when.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

RAISED = "raised"
LOWERED = "lowered"
REMOVED = "removed"
SET = "set"


@dataclass(frozen=True, slots=True)
class LimitChange:
    """One move in what the site was willing to have outstanding for a carrier."""

    id: str
    carrier_id: str
    previous_cents: int
    new_cents: int
    changed_at: datetime
    # What the account owed on the day the decision was taken. A ceiling lowered on an account
    # that was already over it is a different decision from one lowered on an account that had
    # room, and the review cannot tell them apart from the figures alone.
    owed_cents: int | None = None

    @property
    def already_over(self) -> bool:
        """Whether the account was past its new ceiling the moment the decision was taken."""

        return self.owed_cents is not None and self.owed_cents > self.new_cents > 0

    @property
    def direction(self) -> str:
        """What the move was, in the words a credit review uses.

        Removing a limit is not the same as lowering it to zero: zero means the site set a
        ceiling of nothing, and removed means it stopped having a ceiling at all. The two read
        the same on the carrier row, which is exactly why the history keeps them apart.
        """

        if self.new_cents == 0:
            return REMOVED
        if self.previous_cents == 0:
            return SET
        if self.new_cents > self.previous_cents:
            return RAISED
        return LOWERED

    @property
    def delta_cents(self) -> int:
        """How much room the move added (positive) or took away (negative)."""

        return self.new_cents - self.previous_cents
