"""Credit notes: giving money back on an invoice the carrier already holds.

An invoice that has been issued is a document in somebody else's files, so a
dispute settled afterwards cannot rewrite it. The correction is a credit note:
its own number, its own amount, tied to the invoice it reduces. Two rules make
the money trustworthy: a note can only be raised against an invoice that was
actually issued, and the notes against one invoice can never add up to more
than the invoice itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.invoicing import OWING_STATUSES, Invoice, charged, outstanding_cents
from bayline.domain.payments import positive_cents
from bayline.domain.reports_money_dates import month_start_of
from bayline.domain.validation import require_text
from bayline.errors import ConflictError

# Only a charged invoice can be credited: a draft is still being written and a void one was
# taken back. The rule itself is `invoicing.charged`, the same one the money paths read.
CREDITABLE_STATUSES = OWING_STATUSES


@dataclass(frozen=True, slots=True)
class CreditNote:
    """One reduction against one invoice."""

    id: str
    facility_id: str
    invoice_id: str
    carrier_id: str
    number: str
    amount_cents: int
    reason: str
    created_at: datetime
    tax_cents: int = 0
    reversed_at: datetime | None = None

    @property
    def net_cents(self) -> int:
        """The part of the credit that is not tax."""

        return self.amount_cents - self.tax_cents


def _proportional(amount_cents: int, part_cents: int, whole_cents: int) -> int:
    """The part of ``amount_cents`` that belongs to ``part_cents`` of ``whole_cents``.

    Half-up on the cent, because both callers are documents a carrier reads: a
    credit note that rounds down and the invoice it credits round up do not net.
    """

    if whole_cents <= 0:
        return 0
    return (amount_cents * part_cents + whole_cents // 2) // whole_cents


def raised_within(
    note: CreditNote, *, after: datetime | None = None, before: datetime | None = None
) -> bool:
    """Whether a credit note was raised inside a window of days, both ends inclusive.

    The note's own date, not the day it was entered: `credit add --raised-at` writes that
    date, and a list asked for March has to show the note agreed in March even when it was
    typed in April. A note with no date of its own is in no window.
    """

    if after is not None and note.created_at < after:
        return False
    return not (before is not None and note.created_at > before)


@dataclass(frozen=True, slots=True)
class CreditMonth:
    """The credit notes a site raised in one calendar month, and what they came to.

    A note taken back later is still counted in the month it was raised, because that is
    the month the bill it reduced was written in; the take-back is a separate event with
    its own date, and the list shows both so nobody has to guess which month it belongs
    to. ``tax_cents`` is the part of the credit that was tax, which is the figure a site
    claims back.
    """

    month_start: date
    notes: int
    credited_cents: int
    tax_cents: int
    reversed_notes: int
    reversed_cents: int

    @property
    def net_cents(self) -> int:
        """The credit less its tax: what the bill itself lost."""

        return self.credited_cents - self.tax_cents


@dataclass(frozen=True, slots=True)
class CreditCarrier:
    """The credit notes raised against one carrier's bills, added up.

    A site that gives goodwill to everybody wants to know who gets it. The count, the
    money and the tax part are the same three figures the month roll-up prints, read by
    carrier instead of by month, and the take-backs are counted beside them because a
    credit that was reversed cost the site nothing.
    """

    carrier_id: str
    name: str
    notes: int
    credited_cents: int
    tax_cents: int
    reversed_notes: int
    reversed_cents: int

    @property
    def net_cents(self) -> int:
        """The credit less its tax: what the bills themselves lost."""

        return self.credited_cents - self.tax_cents


def credits_by_carrier(*, notes: list[CreditNote], names: dict[str, str]) -> list[CreditCarrier]:
    """Group credit notes by the carrier whose bills they reduced, largest credit first.

    ``notes`` is the list `credit list` prints for the same filters, so the roll-up and
    the list cannot hold different credits. A note whose carrier has no name yet is shown
    under its id rather than dropped, because money given away is never invisible.
    """

    buckets: dict[str, list[int]] = {}
    for note in notes:
        bucket = buckets.setdefault(note.carrier_id, [0, 0, 0, 0, 0])
        bucket[0] += 1
        bucket[1] += note.amount_cents
        bucket[2] += note.tax_cents
        if note.reversed_at is not None:
            bucket[3] += 1
            bucket[4] += note.amount_cents
    rolled = [
        CreditCarrier(
            carrier_id=carrier_id,
            name=names.get(carrier_id, carrier_id),
            notes=figures[0],
            credited_cents=figures[1],
            tax_cents=figures[2],
            reversed_notes=figures[3],
            reversed_cents=figures[4],
        )
        for carrier_id, figures in buckets.items()
    ]
    return sorted(rolled, key=lambda carrier: (-carrier.credited_cents, carrier.name))


def credit_months(*, notes: list[CreditNote], zone: str) -> list[CreditMonth]:
    """Group credit notes by the calendar month they were raised in, oldest first.

    The month is the site's, read from the note's own date, so a note agreed on the last
    day of March stays in March even when the office typed it in April. One loop, so the
    totals of a month can only ever be the sum of the notes in it.
    """

    buckets: dict[date, list[int]] = {}
    for note in notes:
        month = month_start_of(note.created_at, zone)
        bucket = buckets.setdefault(month, [0, 0, 0, 0, 0])
        bucket[0] += 1
        bucket[1] += note.amount_cents
        bucket[2] += note.tax_cents
        if note.reversed_at is not None:
            bucket[3] += 1
            bucket[4] += note.amount_cents
    return [
        CreditMonth(
            month_start=month,
            notes=figures[0],
            credited_cents=figures[1],
            tax_cents=figures[2],
            reversed_notes=figures[3],
            reversed_cents=figures[4],
        )
        for month, figures in sorted(buckets.items())
    ]


def tax_share_cents(invoice: Invoice, amount_cents: int) -> int:
    """The tax part of a credit, at the invoice's own rate and rounded to the cent.

    An invoice of 100 net plus 14 tax credited in full has to come back as 100 net
    and 14 tax, not as 114 with no split, or the two documents do not net.
    """

    return _proportional(amount_cents, invoice.tax_cents, invoice.total_cents)


def tax_left_cents(invoice: Invoice, net_cents: int) -> int:
    """The tax still carried by an invoice once ``net_cents`` of net charges remain.

    A credit note takes back a gross amount and needs the tax inside it; a dispute
    takes a net amount off the charges and needs the tax that is left. Both are the
    same apportionment read from opposite ends, so both are answered here: an
    invoice credited to nothing owes no tax, and one left untouched still owes all
    of it.
    """

    if invoice.subtotal_cents <= 0:
        return invoice.tax_cents if net_cents > 0 else 0
    return _proportional(net_cents, invoice.tax_cents, invoice.subtotal_cents)


def draft_credit(
    *,
    amount: object,
    reason: object,
    invoice: Invoice,
    already_credited_cents: int,
    paid_cents: int = 0,
    written_off_cents: int = 0,
) -> tuple[int, str]:
    """Validate a credit against the invoice it would reduce.

    Returns the amount in cents and the reason as they will be stored.
    """

    if not charged(invoice):
        raise ConflictError(
            f"invoice {invoice.number} is {invoice.status}; only an issued invoice can be credited",
        )
    amount_cents = positive_cents(amount)
    remaining = outstanding_cents(
        invoice,
        credited_cents=already_credited_cents,
        paid_cents=paid_cents,
        written_off_cents=written_off_cents,
    )
    if amount_cents > remaining:
        raise ConflictError(
            f"invoice {invoice.number} has {remaining} cents left to credit, "
            f"so {amount_cents} cannot be credited",
        )
    return amount_cents, require_text(reason, "reason", max_length=200)
