"""Terms and due dates: the two rules every report about a past month reads.

The aging report, the portfolio and the digest all ask whether an invoice had gone out by a
moment and whether it was due inside a window. These pin the edges those questions turn on,
so a later change cannot make one screen answer with a different date than another.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from tests.support import sample_invoice as _invoice

from bayline.domain.invoicing import DEFAULT_PAYMENT_TERM_DAYS, MAX_TERM_DAYS
from bayline.domain.invoicing_terms import due_within, issued_by, term_days
from bayline.errors import ValidationError


def test_a_term_is_the_number_given_and_a_week_is_not_a_number() -> None:
    assert term_days(None) == DEFAULT_PAYMENT_TERM_DAYS
    assert term_days(0) == 0
    assert term_days(MAX_TERM_DAYS) == MAX_TERM_DAYS
    with pytest.raises(ValidationError):
        term_days(True)


def test_a_term_of_a_year_and_a_day_is_not_a_term() -> None:
    with pytest.raises(ValidationError, match="must not be more than 365 days"):
        term_days(MAX_TERM_DAYS + 1)


def test_both_ends_of_a_due_window_belong_to_it() -> None:
    invoice = _invoice(due_at=datetime(2026, 4, 15, tzinfo=timezone.utc))

    assert due_within(invoice, after=datetime(2026, 4, 15, tzinfo=timezone.utc))
    assert due_within(invoice, before=datetime(2026, 4, 15, tzinfo=timezone.utc))
    assert not due_within(invoice, before=datetime(2026, 4, 14, tzinfo=timezone.utc))


def test_an_invoice_that_has_not_gone_out_is_in_no_window_and_ages_from_nothing() -> None:
    invoice = _invoice(status="draft", issued_at=None, due_at=None)

    assert not due_within(invoice)
    assert issued_by(invoice, datetime(2099, 1, 1, tzinfo=timezone.utc)) is None


def test_an_invoice_raised_after_the_moment_had_not_gone_out_by_it() -> None:
    issued = datetime(2026, 5, 2, 9, tzinfo=timezone.utc)
    invoice = _invoice(status="issued", issued_at=issued)

    assert issued_by(invoice, datetime(2026, 5, 2, 8, tzinfo=timezone.utc)) is None
    assert issued_by(invoice, issued) == issued
