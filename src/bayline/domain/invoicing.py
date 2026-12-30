"""Invoices: the bill a carrier receives for its trailers' detention.

An invoice is built from charge lines, one per billed band of each visit, so a
carrier's accounts team can match every line back to a trailer and a day. The
totals are derived from the lines and never stored independently of them: the
service writes both in one transaction.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from bayline.domain.detention import CAP_LINE, ChargeBreakdown, ChargeLine
from bayline.errors import ConflictError, TransitionError, validation_failure
from bayline.money import percent_of

INVOICE_STATUSES = ("draft", "issued", "paid", "void")
# Only these can owe anything: a draft was never sent, a void was taken back.
OWING_STATUSES = ("issued", "paid")
INVOICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("issued", "void"),
    "issued": ("paid", "void"),
    "paid": ("issued",),
    "void": (),
}
LINE_KINDS = ("detention", "storage", "handling", "credit")


def stands(invoice: Invoice) -> bool:
    """Whether the invoice still stands: a void one was taken back and charges nothing.

    Every report that reads a bill has to ask this before it counts the money, and each of
    them used to spell the comparison itself. They call this instead, so a report added later
    cannot leave a void invoice in a total the others keep out.
    """

    return invoice.status != "void"


def charged(invoice: Invoice) -> bool:
    """Whether the invoice was actually charged: a draft was never sent, a void was withdrawn."""

    return invoice.status in OWING_STATUSES


MAX_PERIOD_DAYS = 92
DEFAULT_PAYMENT_TERM_DAYS = 30
# A term longer than a year is a mistake rather than a term: the oldest invoice in
# any real account is settled inside it.
MAX_TERM_DAYS = 365


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    """One billed line on an invoice."""

    id: str
    invoice_id: str
    appointment_id: str | None
    kind: str
    description: str
    quantity_minutes: int
    unit_rate_cents: int
    amount_cents: int
    position: int


@dataclass(frozen=True, slots=True)
class InvoiceLineDraft:
    """A line waiting to be stored with its invoice."""

    appointment_id: str | None
    kind: str
    description: str
    quantity_minutes: int
    unit_rate_cents: int
    amount_cents: int


@dataclass(frozen=True, slots=True)
class Invoice:
    """One carrier invoice for one billing period."""

    id: str
    facility_id: str
    carrier_id: str
    number: str
    period_start: datetime
    period_end: datetime
    status: str
    issued_at: datetime | None
    due_at: datetime | None
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    created_at: datetime
    updated_at: datetime
    lines: tuple[InvoiceLine, ...]
    paid_at: datetime | None = None

    @property
    def is_editable(self) -> bool:
        """Report whether lines may still change."""

        return self.status == "draft"


def draft_period(period_start: datetime, period_end: datetime) -> tuple[datetime, datetime]:
    """Validate a billing period and return it normalised."""

    if period_start.tzinfo is None or period_end.tzinfo is None:
        raise validation_failure("period", "both ends must carry a UTC offset")
    if period_end <= period_start:
        raise validation_failure("period", "end must be after start")
    days = (period_end - period_start).days
    if days > MAX_PERIOD_DAYS:
        raise validation_failure("period", f"must not span more than {MAX_PERIOD_DAYS} days")
    return period_start, period_end


def subtotal_after_credit(invoice: Invoice, cents: int) -> int:
    """The subtotal left after a credit is taken off it, refusing a negative one.

    A draft is edited rather than credited with a note, so the credit lands as a
    line and the subtotal it leaves is what the tax is then charged against. An
    invoice cannot be credited below nothing, and saying so once keeps the
    refusal the same wherever a credit is applied.
    """

    subtotal = invoice.subtotal_cents - cents
    if subtotal < 0:
        raise ConflictError(
            f"a credit of {cents} cents would push invoice {invoice.number} below zero",
        )
    return subtotal


def total_of(subtotal_cents: int, tax_cents: int) -> int:
    """What an invoice comes to: the subtotal plus the tax charged on it.

    A draft being created and a draft whose lines were edited both have to add
    the same two numbers, and a screen that adds them itself is a second answer
    waiting to disagree with the first.
    """

    return subtotal_cents + tax_cents


def totals(lines: tuple[InvoiceLineDraft, ...], tax_basis_points: int) -> tuple[int, int, int]:
    """Return ``(subtotal, tax, total)`` for a set of lines."""

    if tax_basis_points < 0:
        raise validation_failure("tax_basis_points", "must not be negative")
    subtotal = sum(line.amount_cents for line in lines)
    if subtotal < 0:
        raise validation_failure("lines", "must not add up to a negative subtotal")
    tax = percent_of(subtotal, tax_basis_points)
    return subtotal, tax, total_of(subtotal, tax)


def detention_lines(
    *, appointment_id: str | None, reference: str, breakdown: ChargeBreakdown
) -> tuple[InvoiceLineDraft, ...]:
    """Turn one visit's charge into the lines a carrier will read."""

    lines: list[InvoiceLineDraft] = []
    for band in breakdown.lines:
        if band.amount_cents == 0:
            continue
        lines.append(
            InvoiceLineDraft(
                appointment_id=appointment_id,
                kind=_line_kind(band),
                description=_band_description(band, reference),
                quantity_minutes=band.minutes,
                unit_rate_cents=band.rate_cents,
                amount_cents=band.amount_cents,
            )
        )
    return tuple(lines)


def _line_kind(band: ChargeLine) -> str:
    """The invoice line kind a charge line lands as.

    A capped charge's adjustment is a reduction on the invoice, which the stored
    kinds already have a word for.
    """

    return "credit" if band.kind == CAP_LINE else band.kind


def _band_description(band: ChargeLine, reference: str) -> str:
    """The sentence a carrier reads for one band of the charge."""

    if band.kind == CAP_LINE:
        return f"Detention {reference}: contract cap on the visit"
    return (
        f"Detention {reference}: after {_hours(band.starts_after_minutes)} on site, "
        f"{band.increments} x {_increments_label(band.increments)}"
    )


def _hours(minutes: int) -> str:
    hours, remainder = divmod(minutes, 60)
    if hours and remainder:
        return f"{hours}h {remainder}m"
    if hours:
        return f"{hours}h"
    return f"{remainder}m"


def _increments_label(increments: int) -> str:
    return "increment" if increments == 1 else "increments"


def invoice_number(facility_code: str, year: int, sequence: int) -> str:
    """Build the human-facing invoice number, unique per facility and year."""

    if sequence < 1:
        raise validation_failure("sequence", "must be at least 1")
    return f"{facility_code}-{year}-{sequence:05d}"


def can_transition(status: str, target: str) -> bool:
    """Report whether the invoice state machine allows the move."""

    return target in INVOICE_TRANSITIONS.get(status, ())


def transition(
    invoice: Invoice, target: str, *, moment: datetime, term: int | None = None
) -> Invoice:
    """Move an invoice along its lifecycle or refuse loudly."""

    if not can_transition(invoice.status, target):
        allowed = INVOICE_TRANSITIONS.get(invoice.status, ())
        expected = ", ".join(allowed) if allowed else "nothing (the status is final)"
        raise TransitionError(
            f"invoice {invoice.number} is {invoice.status}: the moves it has are {expected}, "
            f"and {target} is not one of them",
        )
    issued_at = invoice.issued_at
    due_at = invoice.due_at
    paid_at = invoice.paid_at
    if target == "issued" and invoice.status == "draft":
        issued_at = moment
        agreed = DEFAULT_PAYMENT_TERM_DAYS if term is None else term
        due_at = moment + timedelta(days=agreed)
    if target == "issued" and invoice.status == "paid":
        # Reopened: a refund gave back money the invoice had been paid with, so it
        # goes back to owing what it owed before - and keeps the date it went out,
        # because a report about a past month still has to age it from there.
        paid_at = None
    if target == "paid":
        paid_at = moment
    return replace(
        invoice,
        status=target,
        issued_at=issued_at,
        due_at=due_at,
        paid_at=paid_at,
        updated_at=moment,
    )


def settled_cents(invoice: Invoice, *, credited_cents: int, paid_cents: int) -> int:
    """Money recorded against an invoice: credit notes plus receipts.

    ``outstanding_cents`` never reads below zero, so it cannot answer "was this
    invoice settled beyond its total" - the one question a books check asks that
    no screen does. This is that sum, written once, so the check and any future
    reader cannot count the same two columns differently.
    """

    return credited_cents + paid_cents


def outstanding_cents(
    invoice: Invoice,
    *,
    credited_cents: int = 0,
    paid_cents: int = 0,
    written_off_cents: int = 0,
) -> int:
    """What the carrier still owes: the total, less credits, receipts and write-offs.

    This is the only place the sum is written. A credit note, a receipt, a write-off, the
    statement, the reminder letter and every report call it, so two screens cannot disagree
    about one invoice. An invoice that was never issued, or one that was voided, owes nothing
    however its total reads.

    A write-off is money the site stopped carrying rather than money it received, so it comes
    off the balance the same way a credit does: what is left to chase is what is left after
    every reason the debt could have shrunk.
    """

    if invoice.status not in OWING_STATUSES:
        return 0
    return max(0, invoice.total_cents - credited_cents - paid_cents - written_off_cents)
