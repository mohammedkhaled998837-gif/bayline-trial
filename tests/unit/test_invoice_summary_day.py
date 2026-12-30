"""The due date a one-line invoice summary prints, read in the site's clock.

An invoice due at half past one in the morning in Cairo is due that day; reading the stored
instant's own date says the day before, which is the day a carrier would argue about.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import sample_invoice

from bayline.cli.commands.invoice_views import summary


def test_a_due_date_just_after_midnight_local_is_that_day() -> None:
    invoice = sample_invoice(due_at=datetime(2026, 4, 1, 23, 30, tzinfo=timezone.utc))

    line = summary(invoice, False, zone="Africa/Cairo")

    assert "due 2026-04-02" in line
    assert "due 2026-04-01" not in line


def test_an_invoice_with_no_due_date_says_nothing_about_one() -> None:
    invoice = sample_invoice(due_at=None)

    assert "due" not in summary(invoice, False, zone="Africa/Cairo")
