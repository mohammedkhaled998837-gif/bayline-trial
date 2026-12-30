"""The cash cuts and the date rules behind them.

Every month, quarter and week cut of a site's cash starts from one of these date helpers,
and the slices themselves are one rule: receipts less refunds, with the unapplied part
carried beside it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.reports_money import (
    CashRow,
)
from bayline.domain.reports_money_cash import month_slices, quarter_slices, week_slices
from bayline.domain.reports_money_dates import month_start_of, quarter_start_of, week_start_of

CAIRO = "Africa/Cairo"
MOMENT = datetime(2026, 5, 14, 9, 0, tzinfo=timezone.utc)


def row(kind: str, cents: int, *, held: int = 0) -> CashRow:
    """One cash movement on the sample moment."""

    return CashRow(
        payment_id=f"pay_{kind}_{cents}",
        kind=kind,
        carrier_id="car_1",
        reference="REF-1",
        received_at=MOMENT,
        amount_cents=cents,
        applied_cents=cents - held,
        unapplied_cents=held,
    )


def test_a_month_starts_on_the_first_in_the_sites_clock() -> None:
    assert month_start_of(MOMENT, CAIRO).isoformat() == "2026-05-01"
    assert quarter_start_of(MOMENT, CAIRO).isoformat() == "2026-04-01"
    assert week_start_of(MOMENT, CAIRO).isoformat() == "2026-05-11"


def test_a_month_slice_nets_refunds_against_receipts() -> None:
    rows = [row("receipt", 5000, held=2000), row("refund", 1000)]

    (slice_,) = month_slices(rows=rows, zone=CAIRO)

    assert slice_.receipts_cents == 5000
    assert slice_.refunds_cents == 1000
    assert slice_.net_cents == 4000
    assert slice_.held_cents == 2000


def test_the_quarter_and_the_week_read_the_same_rows() -> None:
    rows = [row("receipt", 5000)]

    (quarter,) = quarter_slices(rows=rows, zone=CAIRO)
    (week,) = week_slices(rows=rows, zone=CAIRO)

    assert quarter.net_cents == 5000
    assert week.net_cents == 5000
