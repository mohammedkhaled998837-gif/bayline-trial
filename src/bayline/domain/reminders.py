"""What one carrier still owes after its invoices fell due.

A reminder is not a new document type: it is the same invoices an operator would
print one by one, gathered per carrier so the letter says "you owe this much,
for these invoices, this late" instead of leaving accounts payable to add the
pages up themselves.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.carriers import Carrier, credit_room


@dataclass(frozen=True)
class ReminderLine:
    """One overdue invoice as the reminder shows it."""

    number: str
    due_at: datetime
    days_late: int
    outstanding_cents: int
    # The last day the carrier said it would pay, when that day has passed. The letter names
    # it, because a carrier who promised and did not pay is a different call from one who
    # never answered.
    promised_for: date | None = None


@dataclass(frozen=True)
class Reminder:
    """Every overdue invoice of one carrier, oldest first."""

    carrier: Carrier
    lines: tuple[ReminderLine, ...]
    # What the account owes across every yard, and the ceiling it was given. The letter chases
    # one site's money, but the limit is a decision about the account: a carrier that is over it
    # should hear that in the same envelope as the bill, not discover it on another page.
    account_owed_cents: int = 0
    # The ceiling in force on the day the letter is dated, which is not always the one the
    # carrier carries today: a letter about March states what held in March.
    limit_cents: int = 0

    @property
    def credit_room_cents(self) -> int | None:
        """What the account could still owe, or ``None`` when no limit was set."""

        return credit_room(self.limit_cents, self.account_owed_cents)

    @property
    def over_limit(self) -> bool:
        """Whether the account already owes more than the site agreed to carry."""

        room = self.credit_room_cents
        return room is not None and room < 0

    @property
    def total_cents(self) -> int:
        """What the letter's Total overdue line shows."""

        return sum(line.outstanding_cents for line in self.lines)

    @property
    def oldest_days_late(self) -> int:
        """How late the oldest unpaid invoice is."""

        return max(line.days_late for line in self.lines)
