"""The held-money files, read from the module that now owns them.

The holding, ageing and unapplied exports used to share a module with the receipt and refund
files. These tests check each file still starts with its headers, and that the holding file
carries the money a site is still holding for one carrier.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.services.exchange_export_held import (
    AGING_HEADERS,
    HELD_HEADERS,
    UNAPPLIED_HEADERS,
    export_held,
)
from bayline.services.payments import receive_payment
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_each_file_starts_with_the_headers_it_prints() -> None:
    assert HELD_HEADERS[0] == "receipt_id"
    assert AGING_HEADERS[0] == "carrier_id"
    assert UNAPPLIED_HEADERS[0] == "receipt_id"


def test_the_holding_file_carries_the_money_nobody_applied(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receive_payment(
        database, invoice.id, amount="120.00", reference="CHQ-4", actor="amira", moment=MOMENT
    )

    rows = export_held(database, as_of=MOMENT, facility_id=site["facility"]).splitlines()

    assert rows[0].split(",") == list(HELD_HEADERS)
    assert len(rows) == 2
    assert "CHQ-4" in rows[1]
