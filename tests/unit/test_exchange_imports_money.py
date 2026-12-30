"""The receipts and gate imports, in their own module.

Both carry money into the books: a receipts file is cash that arrived, a gate file is the
clock detention is billed from. These tests pin the two refusals the receipts file makes and
that a clean gate row still lands.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import build_site

from bayline.services.exchange_imports_money import (
    RECEIPT_IMPORT_HEADERS,
    import_gate_events,
    import_receipts,
)
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_receipt_file_starts_with_the_headers_it_reads() -> None:
    assert RECEIPT_IMPORT_HEADERS[0] == "carrier_id"
    assert "amount_cents" in RECEIPT_IMPORT_HEADERS


def test_a_receipt_row_lands_as_money_on_account(database: Database) -> None:
    site = build_site(database, MOMENT)
    rows = (
        "carrier_id,reference,amount_cents,applied_cents,received_at\n"
        f"{site['carrier']},CHQ-1,12000,0,2026-03-02T09:00:00+00:00\n"
    )

    report = import_receipts(
        database, rows, facility_id=site["facility"], actor="amira", moment=MOMENT
    )

    assert (report.accepted, report.rejected) == (1, 0)


def test_a_receipt_that_claims_an_allocation_is_refused(database: Database) -> None:
    site = build_site(database, MOMENT)
    rows = (
        "carrier_id,reference,amount_cents,applied_cents,received_at\n"
        f"{site['carrier']},CHQ-2,12000,5000,2026-03-02T09:00:00+00:00\n"
    )

    report = import_receipts(
        database, rows, facility_id=site["facility"], actor="amira", moment=MOMENT
    )

    assert (report.accepted, report.rejected) == (0, 1)


def test_a_gate_file_still_lands(database: Database) -> None:
    site = build_site(database, MOMENT)
    rows = (
        "facility_id,carrier_id,trailer_number,kind,occurred_at,appointment_id\n"
        f"{site['facility']},{site['carrier']},TRL-1,arrival,2026-03-02T10:00:00+00:00,\n"
    )

    report = import_gate_events(database, rows, actor="amira", moment=MOMENT)

    assert report.accepted == 1
