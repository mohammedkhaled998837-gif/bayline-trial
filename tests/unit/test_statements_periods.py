"""The statement read at three distances, in their own module.

The week, month and quarter cuts used to live with the statement itself. These tests check
the three still add up to the statement they cut: a movement is in exactly one week, and the
months total what the weeks do.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.domain.statements_periods import (
    statement_months,
    statement_quarters,
    statement_weeks,
)
from bayline.services.statements import carrier_statement
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _statement(database: Database):
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)
    return carrier_statement(
        database,
        site["carrier"],
        start=datetime(2026, 1, 1, tzinfo=timezone.utc),
        end=datetime(2026, 12, 31, tzinfo=timezone.utc),
    )


def test_the_weeks_add_up_to_the_statement(database: Database) -> None:
    statement = _statement(database)

    weeks = statement_weeks(statement, "UTC")

    assert sum(week.billed_cents for week in weeks) == sum(
        line.amount_cents for line in statement.lines if line.kind == "invoice"
    )


def test_the_months_and_the_quarters_read_the_same_movements(database: Database) -> None:
    statement = _statement(database)

    months = statement_months(statement, "UTC")
    quarters = statement_quarters(statement, "UTC")

    assert sum(month.billed_cents for month in months) == sum(
        quarter.billed_cents for quarter in quarters
    )
    assert months[-1].closing_balance_cents == statement.closing_balance_cents
