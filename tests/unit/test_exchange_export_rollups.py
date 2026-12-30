"""The roll-up CSV files, read from the module that now owns them.

The credit, ageing and dispute exports used to share a module with the portfolio files. These
tests check the files still carry their headers and that a credit export totals the rows the
credit list shows.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.exchange_export_rollups import (
    CREDIT_MONTH_HEADERS,
    DISPUTE_CARRIER_HEADERS,
    export_credits_by_month,
)
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_credit_file_starts_with_its_headers() -> None:
    assert CREDIT_MONTH_HEADERS[0] == "month_start"
    assert DISPUTE_CARRIER_HEADERS[0] == "carrier_id"


def test_a_credit_note_reaches_the_monthly_file(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    issue_credit_note(
        database, invoice.id, amount="10.00", reason="goodwill", actor="amira", moment=MOMENT
    )

    rows = export_credits_by_month(
        database,
        site["facility"],
        raised_after=MOMENT.replace(day=1),
        raised_before=MOMENT.replace(day=28),
    ).splitlines()

    assert rows[0].split(",") == list(CREDIT_MONTH_HEADERS)
    assert rows[1].startswith("2026-03-01,1,1000")
