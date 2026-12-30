"""The morning work: one list of the accounts that need something today.

A collector opens the tool with three questions and no order to them - which promises were
broken, which disputes are blocking a bill, which invoices are simply late. Each has its own
report, and reading three reports to build one call list is how a promise gets missed. This
puts the three into one list with a rank, so the order is a decision the product made once
instead of one the operator makes every morning.
"""

from __future__ import annotations

from dataclasses import dataclass

# A promise the carrier did not keep is the first call: the site agreed to wait, the day went
# by, and nothing arrived. A dispute is next, because the money is blocked until it is
# answered. An account past its credit limit is a decision rather than a call - keep billing or
# stop - so it comes before the plain late bills, which are the rest of the list, oldest first.
PROMISE_PAST_ITS_DAY = "promise"
DISPUTE = "dispute"
OVER_LIMIT = "limit"
CHASE = "chase"

PRIORITY = {PROMISE_PAST_ITS_DAY: 0, DISPUTE: 1, OVER_LIMIT: 2, CHASE: 3}

KINDS = (PROMISE_PAST_ITS_DAY, DISPUTE, OVER_LIMIT, CHASE)


@dataclass(frozen=True, slots=True)
class WorkItem:
    """One account on the morning list."""

    kind: str
    carrier_id: str
    subject: str
    days: int
    amount_cents: int
    note: str
    # The site the call is about. A single site's list leaves it empty; a group's list needs
    # it, because the same carrier can be late at two yards and the calls are different ones.
    site_code: str = ""


def worklist(items: list[WorkItem]) -> list[WorkItem]:
    """The items in the order the calls are made.

    The kind decides the group, the age decides the order inside it, and the money decides
    the tie: two invoices the same age are not the same call when one is ten times the other.
    The site is the last tie-break, so a group's list stays in one order however the rows
    came back.
    """

    return sorted(
        items,
        key=lambda item: (
            PRIORITY[item.kind],
            -item.days,
            -item.amount_cents,
            item.site_code,
        ),
    )
