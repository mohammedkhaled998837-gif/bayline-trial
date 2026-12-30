"""What a carrier said it would pay, and the day it said so.

A promise to pay is not money: nothing moved and the invoice still owes what it owed. It is
a date the site agreed to wait until, and the site is allowed to hold the carrier to it. Two
things follow, and both are rules rather than conventions: a promise is only worth recording
against a bill that is actually owed, and a promise cannot be for a day that has already
passed, because a carrier that promises yesterday is a carrier that has not paid.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.invoicing import Invoice, charged, outstanding_cents
from bayline.domain.payments import positive_cents
from bayline.errors import ConflictError, validation_failure

OPEN = "open"
KEPT = "kept"
BROKEN = "broken"


@dataclass(frozen=True, slots=True)
class Promise:
    """One day a carrier said it would pay an invoice by."""

    id: str
    facility_id: str
    invoice_id: str
    carrier_id: str
    amount_cents: int
    promised_for: date
    note: str
    created_at: datetime
    kept_at: datetime | None = None
    broken_at: datetime | None = None
    broken_reason: str | None = None

    @property
    def state(self) -> str:
        """Whether the promise is still being waited on, or how it ended."""

        if self.kept_at is not None:
            return KEPT
        if self.broken_at is not None:
            return BROKEN
        return OPEN


def draft_promise(
    *,
    amount: object,
    promised_for: date,
    note: object,
    invoice: Invoice,
    credited_cents: int,
    paid_cents: int,
    refunded_cents: int,
    written_off_cents: int,
    today: date,
    open_promises: Sequence[Promise] = (),
    open_disputes: int = 0,
) -> tuple[int, str]:
    """Check a promise against the bill it is about, and answer what to store.

    Only an issued invoice carries a debt to promise against. The promised amount cannot
    pass what the invoice still owes, since the carrier cannot promise money the site is not
    owed, and the day cannot be one that has already gone by.
    """

    if not charged(invoice):
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; a promise to pay needs an "
            "issued invoice",
        )
    cents = positive_cents(amount)
    owed = outstanding_cents(
        invoice,
        credited_cents=credited_cents,
        paid_cents=paid_cents - refunded_cents,
        written_off_cents=written_off_cents,
    )
    if cents > owed:
        raise ConflictError(
            f"invoice {invoice.number} has {owed} cents left to promise, so {cents} "
            "cannot be promised",
        )
    if open_disputes:
        raise ConflictError(
            f"invoice {invoice.number} has {open_disputes} open dispute(s); a carrier "
            "disputing a bill is not promising to pay it",
        )
    if promised_for < today:
        raise validation_failure("promised_for", "cannot be a day that has already passed")
    _one_open_promise(invoice, open_promises)
    return cents, _note_text(note)


def _one_open_promise(invoice: Invoice, open_promises: Sequence[Promise]) -> None:
    """Refuse a second promise on a bill that already has one being waited on.

    Two open promises on one invoice give the site two days to wait for and no way to say
    which one the carrier meant: the collector either waits too long or chases on the day
    the carrier was told about. A promise that ended is history and does not block the next
    one, which is how a carrier who promised again after breaking the first is recorded.
    """

    waiting = [promise for promise in open_promises if promise.state == OPEN]
    if not waiting:
        return
    soonest = min(waiting, key=lambda promise: (promise.promised_for, promise.id))
    raise ConflictError(
        f"invoice {invoice.number} already has a promise for "
        f"{soonest.promised_for.isoformat()}; close it before promising another day",
    )


def _note_text(note: object) -> str:
    """The note as it will be stored: optional, but bounded."""

    text = str(note).strip() if note is not None else ""
    if len(text) > 200:
        raise validation_failure("note", "must be 200 characters or fewer")
    return text


def draft_break(promise: Promise, *, reason: object) -> str:
    """Check that a promise can be marked broken, and answer the reason to store.

    A promise ends once. Marking it kept after it was broken, or broken twice, would leave
    two endings on one promise and no way to say which one the site acted on.
    """

    if promise.state == KEPT:
        raise ConflictError(f"promise {promise.id} was already kept")
    if promise.state == BROKEN:
        raise ConflictError(f"promise {promise.id} was already marked broken")
    text = str(reason).strip() if reason is not None else ""
    if not text:
        raise validation_failure("reason", "must say what the carrier did instead")
    if len(text) > 200:
        raise validation_failure("reason", "must be 200 characters or fewer")
    return text


def draft_keep(promise: Promise) -> None:
    """Check that a promise can be marked kept."""

    if promise.state == KEPT:
        raise ConflictError(f"promise {promise.id} was already kept")
    if promise.state == BROKEN:
        raise ConflictError(f"promise {promise.id} was already marked broken")


def holds_the_letter(promise: Promise, *, as_of: date) -> bool:
    """Whether this promise keeps its invoice out of a letter dated ``as_of``.

    A promise the carrier gave for a day that has not arrived is the site's own word that it
    will wait: chasing the account on the way to that day says the promise was not heard. The
    moment the promised day is behind the letter, the promise stops holding anything - a
    broken promise is chased like any other debt, and an open one whose day passed is chased
    too, because the carrier did not keep it and nobody has closed it.
    """

    return promise.state == OPEN and promise.promised_for >= as_of
