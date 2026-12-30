"""The refund cuts: the week money went back in, and the month it went back in.

A refund is dated when the money left, so both cuts read that date and neither can place a
refund in a period the other puts somewhere else. These tests pin the two against each other.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from tests.support import sample_refund

from bayline.domain.reports_money_refunds import (
    refund_months,
    refund_weeks,
)

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_refunds_are_grouped_by_the_month_they_went_out() -> None:
    refunds = [
        sample_refund(refunded_at=MOMENT, amount_cents=500),
        replace(
            sample_refund(refunded_at=datetime(2026, 3, 31, 23, 0, tzinfo=timezone.utc)),
            id="ref_2",
            amount_cents=700,
        ),
        replace(
            sample_refund(refunded_at=datetime(2026, 4, 1, 1, 0, tzinfo=timezone.utc)),
            id="ref_3",
            amount_cents=200,
            invoice_id=None,
        ),
    ]

    months = refund_months(refunds=refunds, zone="UTC")

    assert [
        (month.month_start.isoformat(), month.refunds, month.total_cents, month.on_account_cents)
        for month in months
    ] == [
        ("2026-03-01", 2, 1200, 0),
        ("2026-04-01", 1, 200, 200),
    ]


def test_the_refund_months_add_up_to_the_weeks() -> None:
    refunds = [
        sample_refund(refunded_at=MOMENT, amount_cents=500),
        replace(
            sample_refund(refunded_at=datetime(2026, 4, 2, 9, 0, tzinfo=timezone.utc)),
            id="ref_2",
            amount_cents=700,
        ),
    ]

    weeks = refund_weeks(refunds=refunds, zone="UTC")
    months = refund_months(refunds=refunds, zone="UTC")

    assert sum(week.total_cents for week in weeks) == sum(month.total_cents for month in months)
    assert sum(week.on_account_cents for week in weeks) == sum(
        month.on_account_cents for month in months
    )
