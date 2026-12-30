"""The carrier-facing files stayed whole after the move.

The statement, its cuts and the receipt trail used to share a module with the register
exports. These tests check the statement file still carries its headers and the receipt trail
still names the money that moved.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.support import billed_invoice, build_site

from bayline.services.exchange_export_statement import (
    RECEIPT_TRAIL_HEADERS,
    STATEMENT_HEADERS,
    export_receipt_trail,
    export_statement,
)
from bayline.services.payments import allocate_payment, receive_payment
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_the_statement_file_starts_with_its_headers(database: Database) -> None:
    site = build_site(database, MOMENT)
    billed_invoice(database, site, MOMENT)

    rows = export_statement(
        database,
        site["carrier"],
        start=MOMENT - timedelta(days=60),
        end=MOMENT + timedelta(days=60),
    ).splitlines()

    assert rows[0].split(",") == list(STATEMENT_HEADERS)
    assert len(rows) > 1


def test_the_receipt_trail_names_the_receipt_it_walks(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount="50.00", reference="CHQ-3", actor="amira", moment=MOMENT
    )
    allocate_payment(database, receipt.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    rows = export_receipt_trail(database, receipt.id).splitlines()

    assert rows[0].split(",") == list(RECEIPT_TRAIL_HEADERS)
    assert "CHQ-3" in "\n".join(rows[1:])
