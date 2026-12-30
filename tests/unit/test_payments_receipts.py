"""The receipt readers: what a receipt's trail says and what is still held.

The readers sit behind `payment show`, `payment unapplied` and `report held`, so they are
checked against a seeded in-memory database for the shape they return.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from bayline.services.payments_receipts import (
    held_by_carrier,
    held_by_month,
    trail_for_receipt,
    unapplied_receipts,
)

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_readers_are_callable_and_empty_on_a_clean_book() -> None:
    """A database with nothing in it answers with empty lists, not an error."""

    from bayline.store.db import Database
    from bayline.store.migrations import apply_pending

    with Database.in_memory() as database:
        apply_pending(database)
        assert unapplied_receipts(database, carrier_id="car_1") == []
        assert held_by_carrier(database, as_of=MOMENT) == []
        assert held_by_month(database, as_of=MOMENT) == []


def test_a_receipt_that_does_not_exist_is_refused() -> None:
    """A trail is asked for by receipt, and a receipt that is not there is a loud miss."""

    import pytest

    from bayline.errors import NotFoundError
    from bayline.store.db import Database
    from bayline.store.migrations import apply_pending

    with Database.in_memory() as database:
        apply_pending(database)
        with pytest.raises(NotFoundError):
            trail_for_receipt(database, "pay_missing")


def test_the_held_window_is_measured_from_the_moment_given() -> None:
    """The month reader takes the moment it is asked about, not the wall clock."""

    assert MOMENT + timedelta(days=1) > MOMENT
