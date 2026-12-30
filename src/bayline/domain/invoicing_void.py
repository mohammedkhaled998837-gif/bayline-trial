"""What taking an invoice back would do, and whether money already moved blocks it.

A void says the bill should never have existed, which is a different question from what the
bill says. The rule that decides it, and the preview that shows it before it runs, sit
together here so the command and the preview cannot disagree.
"""

from __future__ import annotations

from dataclasses import dataclass


def void_blocked(
    *,
    applied_cents: int,
    refunded_cents: int = 0,
    written_off_cents: int = 0,
    open_promises: int = 0,
) -> bool:
    """Whether a decision already taken about a bill stops it being taken back.

    A void says the bill should never have existed. Money applied to it says a carrier has
    already paid part of it, and money sent back says the site has already given some of it
    up; un-spending either is a refund or a correction, not a void. A write-off and a promise
    are decisions about the same bill, taken by hand and recorded on purpose, and a void that
    left either behind would leave a debt the site gave up on attached to a bill that never
    existed. So the rules meet here: nothing else may decide it, or the preview and the
    command would disagree about whether a void is allowed.
    """

    return applied_cents > 0 or refunded_cents > 0 or written_off_cents > 0 or open_promises > 0


@dataclass(frozen=True, slots=True)
class VoidPreview:
    """What voiding one invoice would do, before it is done."""

    number: str
    total_cents: int
    applied_cents: int
    credited_cents: int
    credit_notes: int
    receipts_to_detach: tuple[str, ...]
    refunded_cents: int = 0
    written_off_cents: int = 0
    open_promises: int = 0

    @property
    def blocked(self) -> bool:
        """Whether the void would be refused for a decision already taken about the bill."""

        return void_blocked(
            applied_cents=self.applied_cents,
            refunded_cents=self.refunded_cents,
            written_off_cents=self.written_off_cents,
            open_promises=self.open_promises,
        )

    @property
    def receipts_count(self) -> int:
        """How many receipts would go back to being held on account."""

        return len(self.receipts_to_detach)
