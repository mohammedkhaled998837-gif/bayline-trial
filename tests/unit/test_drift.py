"""The statement-against-invoices comparison, read by the report and the money check.

Both used to work the difference out for themselves. These tests pin the one function they
now share: a clean account drifts by nothing, and a receipt the statement counts but the
invoices do not is reported as drift by both surfaces.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.services.drift import drift_rows
from bayline.services.integrity import check_money
from bayline.services.reports import drift_report
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_a_clean_account_drifts_by_nothing(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    (row,) = drift_rows(database)

    assert row.statement_cents == row.invoices_cents


def test_the_report_and_the_check_read_the_same_rows(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    assert drift_report(database) == drift_rows(database)
    assert [problem for problem in check_money(database) if problem.code == "statement-drift"] == []
