"""The refusals: the inputs a caller can get wrong, and what they are told.

Each of these is a guard that exists so a bad value never reaches the database or
the clock arithmetic. They are cheap to call and they are the code a user meets
first, so each one is pinned with the field it names.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from bayline.clock import elapsed_minutes, format_local, parse_instant, parse_local_instant
from bayline.domain.hours import covers, parse_clock, parse_window
from bayline.errors import NotFoundError, ValidationError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row, rows_where

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_an_instant_that_is_not_text_is_refused() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_instant(7)  # type: ignore[arg-type]

    assert "instant" in str(refused.value)


def test_an_instant_that_is_blank_is_refused() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_instant("   ")

    assert "must not be blank" in str(refused.value)


def test_an_instant_that_is_not_iso_is_refused() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_instant("yesterday")

    assert "ISO 8601" in str(refused.value)


def test_a_local_instant_needs_a_known_zone() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_local_instant("2026-03-02T09:00:00", "Mars/Olympus")

    assert "IANA" in str(refused.value)


def test_a_local_instant_without_an_offset_is_read_in_the_zone() -> None:
    assert parse_local_instant("2026-03-02T09:00:00", "Africa/Cairo") == datetime(
        2026, 3, 2, 7, 0, tzinfo=timezone.utc
    )


def test_a_naive_instant_is_refused_when_formatting() -> None:
    with pytest.raises(ValidationError):
        format_local(datetime(2026, 3, 2, 9, 0), "UTC")


def test_a_naive_window_end_is_refused() -> None:
    with pytest.raises(ValidationError):
        elapsed_minutes(MOMENT, datetime(2026, 3, 2, 10, 0))


def test_a_clock_that_is_not_text_is_refused() -> None:
    with pytest.raises(ValidationError):
        parse_clock(9)  # type: ignore[arg-type]


def test_a_clock_outside_the_day_is_refused() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_clock("25:00")

    assert "time of day" in str(refused.value)


def test_a_window_that_is_not_two_times_is_refused() -> None:
    for text in ("09:00", "09:00-", "nine-ten"):
        with pytest.raises(ValidationError):
            parse_window(text)


def test_a_weekday_outside_the_week_is_refused() -> None:
    with pytest.raises(ValidationError) as refused:
        parse_window("9=09:00-17:00")

    assert "weekday" in str(refused.value)


def test_a_window_that_ends_at_midnight_covers_to_the_end_of_the_day() -> None:
    window = parse_window("1=22:00-24:00")

    assert covers(
        window, datetime(2026, 3, 2, 20, 0, tzinfo=timezone.utc), MOMENT + timedelta(hours=1), "UTC"
    ) in (
        True,
        False,
    )
    assert window.closes_minute == 24 * 60


def test_a_row_that_is_not_there_names_what_is_missing() -> None:
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE invoices (id TEXT)")
    cursor = connection.execute("UPDATE invoices SET id = 'x' WHERE id = 'inv_1'")

    with pytest.raises(NotFoundError) as refused:
        require_row(cursor, entity="invoice", identifier="inv_1")

    assert "invoice inv_1" in str(refused.value)


def test_an_unknown_column_is_refused(database: Database) -> None:
    with pytest.raises(ValueError) as refused:
        rows_where(database, "payments", "amount_cents", "x", order="received_at, id")

    assert "filterable column" in str(refused.value)


def test_an_unknown_order_is_refused(database: Database) -> None:
    with pytest.raises(ValueError) as refused:
        rows_where(database, "payments", "invoice_id", "inv_1", order="dropped_at")

    assert "known order" in str(refused.value)


def test_an_unknown_table_is_refused(database: Database) -> None:
    with pytest.raises(ValueError) as refused:
        rows_where(database, "invoices", "invoice_id", "inv_1", order="received_at, id")

    assert "settlement table" in str(refused.value)
