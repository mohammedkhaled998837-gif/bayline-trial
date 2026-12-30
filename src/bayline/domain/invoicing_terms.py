"""The payment terms an invoice is issued on, and the dates a report asks about.

An invoice's term is the number of days the site agreed with the carrier, so it is given
rather than assumed; its due date follows from the term. Every report that asks whether an
invoice was due yet, or whether it had gone out, reads those two rules from here, so the
list, the aging report, the portfolio and the digest cannot answer with different dates.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.invoicing import DEFAULT_PAYMENT_TERM_DAYS, MAX_TERM_DAYS, Invoice
from bayline.errors import validation_failure


def term_days(days: object, *, default: int = DEFAULT_PAYMENT_TERM_DAYS) -> int:
    """The payment term an invoice is issued on, in days.

    A site can bill a carrier on terms it agreed with that carrier, so the term is a
    number the issuer gives rather than a constant. Zero means due on the day it went
    out, which is a real term for a cash account; a negative one is not a term at all.
    """

    if days is None:
        return default
    if isinstance(days, bool) or not isinstance(days, int):
        raise validation_failure("term", "must be a whole number of days")
    if days < 0:
        raise validation_failure("term", "must not be negative")
    if days > MAX_TERM_DAYS:
        raise validation_failure("term", f"must not be more than {MAX_TERM_DAYS} days")
    return days


def due_within(
    invoice: Invoice, *, after: datetime | None = None, before: datetime | None = None
) -> bool:
    """Whether an invoice falls due inside a window of due dates.

    Both ends are inclusive: an operator who asks for the invoices due up to the
    fifteenth means the fifteenth too. An invoice with no due date is in no window,
    because there is no date to compare, and an invoice that has not been issued has
    no due date yet.
    """

    if invoice.due_at is None:
        return False
    if after is not None and invoice.due_at < after:
        return False
    return not (before is not None and invoice.due_at > before)


def issued_by(invoice: Invoice, moment: datetime) -> datetime | None:
    """When this invoice went out, if it went out by ``moment``.

    A report about a past month does not know about an invoice raised after it,
    and the aging report, the portfolio and the digest all have to agree on that
    or two screens answer a question about the past with different numbers. The
    moment comes back rather than a bare yes, so a caller that needs to age the
    invoice does not have to reach for the column again.
    """

    if invoice.issued_at is None or invoice.issued_at > moment:
        return None
    return invoice.issued_at
