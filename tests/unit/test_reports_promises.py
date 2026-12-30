"""The promise report: how many days the site waited, and how many held.

The rows are the same list the invoice shows; what the report adds is the count per carrier
and the month the money was promised for, which is why the tests read both.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from bayline.domain.promises import Promise
from bayline.domain.reports_promises import (
    promise_months,
    promises_between,
    promises_by_carrier,
    promises_past_their_day,
)

MARCH = date(2026, 3, 1)
CREATED = datetime(2026, 2, 20, tzinfo=timezone.utc)


def _row(
    identifier: str,
    *,
    carrier: str = "car_1",
    amount: int = 1000,
    promised_for: date = date(2026, 3, 10),
    kept: bool = False,
    broken: bool = False,
    kept_on: date | None = None,
) -> Promise:
    return Promise(
        id=identifier,
        facility_id="fac_1",
        invoice_id=f"inv_{identifier}",
        carrier_id=carrier,
        amount_cents=amount,
        promised_for=promised_for,
        note="",
        created_at=CREATED,
        kept_at=(
            CREATED
            if kept and kept_on is None
            else (
                datetime.combine(kept_on, datetime.min.time(), tzinfo=timezone.utc)
                if kept_on
                else None
            )
        ),
        broken_at=CREATED if broken else None,
        broken_reason="late" if broken else None,
    )


def test_only_the_promises_for_days_inside_the_window_count() -> None:
    rows = [
        _row("a", promised_for=date(2026, 3, 1)),
        _row("b", promised_for=date(2026, 3, 31)),
        _row("c", promised_for=date(2026, 4, 1)),
    ]

    inside = promises_between(rows, start=MARCH, end=date(2026, 4, 1))

    assert [row.id for row in inside] == ["a", "b"]


def test_a_carrier_is_counted_by_how_its_promises_ended() -> None:
    rows = [
        _row("a", amount=1000, kept=True),
        _row("b", amount=2000, broken=True),
        _row("c", amount=500),
    ]

    rolled = promises_by_carrier(rows, zone="UTC")

    assert len(rolled) == 1
    assert rolled[0].promises == 3
    assert rolled[0].kept == 1
    assert rolled[0].broken == 1
    assert rolled[0].open == 1
    assert rolled[0].promised_cents == 3500
    assert rolled[0].kept_cents == 1000


def test_the_carrier_that_promised_most_comes_first() -> None:
    rows = [
        _row("a", carrier="car_small", amount=1000),
        _row("b", carrier="car_big", amount=9000),
    ]

    assert [row.carrier_id for row in promises_by_carrier(rows, zone="UTC")] == [
        "car_big",
        "car_small",
    ]


def test_the_months_come_from_the_day_the_money_was_promised_for() -> None:
    rows = [
        _row("a", promised_for=date(2026, 4, 3), kept=True),
        _row("b", promised_for=date(2026, 3, 9)),
        _row("c", promised_for=date(2026, 4, 20), broken=True),
    ]

    months = promise_months(rows)

    assert [row.month_start for row in months] == [date(2026, 3, 1), date(2026, 4, 1)]
    assert months[1].promises == 2
    assert months[1].kept == 1
    assert months[1].broken == 1
    assert months[1].promised_cents == 2000


def test_a_promise_whose_day_passed_and_is_still_open_is_named() -> None:
    rows = [
        _row("a", promised_for=date(2026, 3, 5)),
        _row("b", promised_for=date(2026, 3, 20)),
        _row("c", promised_for=date(2026, 3, 6), kept=True),
        _row("d", promised_for=date(2026, 3, 7), broken=True),
    ]

    late = promises_past_their_day(rows, today=date(2026, 3, 10))

    assert [row.id for row in late] == ["a"]


def test_a_promise_for_today_is_not_past_its_day() -> None:
    rows = [_row("a", promised_for=date(2026, 3, 10))]

    assert promises_past_their_day(rows, today=date(2026, 3, 10)) == []


def test_a_carrier_is_told_how_late_it_pays_the_promises_it_keeps() -> None:
    """Two days late and one day late average to one and a half; an open promise is out."""

    rows = [
        _row("a", promised_for=date(2026, 3, 10), kept=True, kept_on=date(2026, 3, 12)),
        _row("b", promised_for=date(2026, 3, 11), kept=True, kept_on=date(2026, 3, 12)),
        _row("c", promised_for=date(2026, 3, 12)),
    ]

    rolled = promises_by_carrier(rows, zone="UTC")

    assert rolled[0].kept == 2
    assert rolled[0].kept_late_days == 1.5


def test_a_promise_kept_early_counts_as_negative_days() -> None:
    """A carrier that paid before its day is not late, and the figure says so."""

    rows = [_row("a", promised_for=date(2026, 3, 10), kept=True, kept_on=date(2026, 3, 8))]

    assert promises_by_carrier(rows, zone="UTC")[0].kept_late_days == -2.0


def test_a_carrier_that_kept_nothing_has_no_late_average() -> None:
    rows = [_row("a", promised_for=date(2026, 3, 10), broken=True)]

    assert promises_by_carrier(rows, zone="UTC")[0].kept_late_days is None
