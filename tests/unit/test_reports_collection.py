"""How long carriers take to pay, measured from the invoice to the money.

The gap between an invoice going out and the money landing is the only collection figure a
site has. These pin the edges: an unpaid or unissued invoice is not a fast payer, and the
site's own figure counts the money, not the head count.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bayline.domain.reports_collection import (
    collection,
    collection_months,
    collection_quarters,
    paid_between,
)
from bayline.services.reports_collection import collection_csv

START = datetime(2026, 4, 1, tzinfo=timezone.utc)
END = datetime(2026, 5, 1, tzinfo=timezone.utc)


def _row(
    invoice_id: str, carrier: str, *, issued_days: int, paid_days: int, cents: int
) -> tuple[str, str, str, datetime, datetime, int]:
    issued = START + timedelta(days=issued_days)
    return (
        invoice_id,
        carrier,
        invoice_id.upper(),
        issued,
        START + timedelta(days=paid_days),
        cents,
    )


def test_only_invoices_paid_inside_the_window_are_counted() -> None:
    rows = paid_between(
        [
            _row("a", "car_1", issued_days=1, paid_days=10, cents=1000),
            _row("b", "car_1", issued_days=1, paid_days=40, cents=1000),
        ],
        start=START,
        end=END,
    )

    assert [row.invoice_id for row in rows] == ["a"]


def test_an_invoice_that_never_went_out_is_not_a_fast_payer() -> None:
    never_issued = ("c", "car_1", "C", None, START + timedelta(days=3), 500)
    never_paid = ("d", "car_1", "D", START, None, 500)

    assert paid_between([never_issued, never_paid], start=START, end=END) == []


def test_the_site_figure_counts_the_money_and_the_carrier_figure_counts_the_invoices() -> None:
    found = collection(
        paid_between(
            [
                _row("big", "car_1", issued_days=0, paid_days=90, cents=100_000),
                _row("small", "car_1", issued_days=0, paid_days=10, cents=100),
            ],
            start=START,
            end=START + timedelta(days=365),
        )
    )

    assert found.average_days == 50
    assert round(found.weighted_days, 2) == 89.92
    assert found.carriers[0].slowest_days == 90
    assert found.carriers[0].fastest_days == 10


def test_a_carrier_that_paid_nothing_is_not_a_row_of_zero_days() -> None:
    found = collection([])

    assert found.carriers == ()
    assert found.average_days == 0
    assert found.total_cents == 0


def test_two_carriers_are_read_apart_and_totalled_together() -> None:
    found = collection(
        paid_between(
            [
                _row("a", "car_2", issued_days=0, paid_days=20, cents=2000),
                _row("b", "car_1", issued_days=0, paid_days=10, cents=1000),
            ],
            start=START,
            end=END,
        )
    )

    assert [row.carrier_id for row in found.carriers] == ["car_1", "car_2"]
    assert found.total_cents == 3000
    assert round(found.weighted_days, 2) == 16.67


def test_the_month_cut_names_the_month_the_money_landed_in() -> None:
    """A payment on the last night of a month belongs to that month, in the site's clock."""

    rows = paid_between(
        [
            _row("a", "car_1", issued_days=0, paid_days=2, cents=1000),
            _row("b", "car_1", issued_days=0, paid_days=33, cents=3000),
        ],
        start=START,
        end=START + timedelta(days=365),
    )

    months = collection_months(rows, zone="UTC")

    assert [month.month_start.isoformat() for month in months] == ["2026-04-01", "2026-05-01"]
    assert months[0].total_cents == 1000
    assert months[1].invoices == 1


def test_the_month_cut_reads_the_site_clock_not_the_utc_clock() -> None:
    """Half past ten on the last night of January in UTC is February in Cairo."""

    late = (
        "c",
        "car_1",
        "C",
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        datetime(2026, 1, 31, 22, 30, tzinfo=timezone.utc),
        500,
    )

    rows = paid_between([late], start=START - timedelta(days=365), end=START + timedelta(days=365))

    assert collection_months(rows, zone="UTC")[0].month_start.isoformat() == "2026-01-01"
    assert collection_months(rows, zone="Africa/Cairo")[0].month_start.isoformat() == "2026-02-01"


def test_the_csv_carries_the_days_a_script_would_have_to_recompute() -> None:
    """The exported rows say the gap, so nobody re-derives it from two timestamps by hand."""

    found = collection(
        paid_between(
            [_row("a", "car_1", issued_days=0, paid_days=30, cents=2500)],
            start=START,
            end=START + timedelta(days=365),
        )
    )

    lines = collection_csv(found).splitlines()

    assert lines[0] == "number,carrier,invoice_id,issued_at,paid_at,days,total_cents"
    assert lines[1].split(",")[-2:] == ["30.00", "2500"]


def test_the_quarter_cut_fills_the_same_field_the_month_cut_fills() -> None:
    """A quarter is three months, and it is named by the first day of the first of them."""

    rows = paid_between(
        [
            _row("a", "car_1", issued_days=0, paid_days=2, cents=1000),
            _row("b", "car_1", issued_days=0, paid_days=95, cents=3000),
        ],
        start=START,
        end=START + timedelta(days=365),
    )

    quarters = collection_quarters(rows, zone="UTC")

    assert [row.month_start.isoformat() for row in quarters] == ["2026-04-01", "2026-07-01"]
    assert sum(row.total_cents for row in quarters) == sum(row.total_cents for row in rows)
