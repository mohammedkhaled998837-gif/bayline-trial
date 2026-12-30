"""The dispute roll-ups stayed in their own module after the move.

The roll-ups and the acceptance plan used to share a module with the writes. These tests pin
the two that a site reads before it acts: the open list and the per-carrier total, plus the
preview that says what accepting would cost.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.services.disputes import open_dispute
from bayline.services.disputes_rollups import (
    contested_cents,
    disputes_by_carrier,
    open_disputes,
    plan_acceptance,
)
from bayline.store import repositories
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def plan_cents(database: Database, dispute_id: str) -> int:
    """The most the acceptance plan will let a site credit."""

    return contested_cents(database, repositories.disputes.get(database, dispute_id))


def _contested(database: Database) -> tuple[str, str]:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    dispute = open_dispute(
        database,
        invoice_id=invoice.id,
        reason="detention hours wrong",
        actor="amira",
        moment=MOMENT,
    )
    return dispute.id, invoice.id


def test_the_open_list_reads_the_dispute_that_was_opened(database: Database) -> None:
    dispute_id, _invoice_id = _contested(database)

    rows = open_disputes(database)

    assert [row.dispute.id for row in rows] == [dispute_id]
    assert rows[0].contested_cents == 5000


def test_the_carrier_rollup_totals_the_rows_it_came_from(database: Database) -> None:
    _dispute_id, _invoice_id = _contested(database)

    rows = open_disputes(database)
    by_carrier = disputes_by_carrier(rows)

    assert sum(row.contested_cents for row in by_carrier) == sum(
        row.contested_cents for row in rows
    )


def test_accepting_a_dispute_is_previewed_before_it_is_written(database: Database) -> None:
    dispute_id, invoice_id = _contested(database)

    plan = plan_acceptance(database, dispute_id, credit_cents=plan_cents(database, dispute_id))

    assert plan.dispute.id == dispute_id
    assert plan.invoice.id == invoice_id
    assert plan.owed_after_cents == plan.invoice.total_cents - plan.credit_cents
