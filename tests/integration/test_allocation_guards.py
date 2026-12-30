"""Money may not land on another carrier's bill, whichever door it comes through.

Four commands can put a receipt against an invoice - `payment allocate`, `payment spread`,
`payment settle` and `invoice pay` - and each one is a way for a wrong carrier's money to
settle the wrong bill. These are the regressions: every door refuses, the invoice is left
exactly as it was, and the receipt keeps its money on account.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    add_carrier,
    add_contract,
    add_door,
    book,
    cli,
    draft_invoice,
    gate,
    site_ids,
)


def two_carriers(site: Path) -> tuple[str, str, str, str]:
    """One site, one issued invoice for ACME, and a receipt that came from OTHER."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)
    for status in ("confirmed", "checked_in"):
        cli(site, "appointment", "advance", "--id", appointment_id, "--status", status)
    for kind, at in (
        ("arrival", "2026-03-02T10:00:00"),
        ("departure", "2026-03-03T12:00:00"),
    ):
        gate(site, facility_id, carrier_id, kind, at, appointment_id=appointment_id)
    _, out = draft_invoice(site, facility_id, carrier_id)
    invoice_id = json.loads(out)["id"]
    cli(site, "invoice", "issue", "--id", invoice_id)
    other = add_carrier(site, code="OTHER")
    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--carrier",
        other,
        "--facility",
        facility_id,
        "--amount",
        "60.00",
        "--reference",
        "OTHER-1",
        "--received-at",
        "2026-03-06T10:00:00",
    )
    assert status == 0, err
    return facility_id, invoice_id, json.loads(out)["id"], other


def outstanding(site: Path, invoice_id: str) -> int:
    """What the invoice still owes, read from the invoice itself."""

    payload = json.loads(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    return int(payload["outstanding_cents"])


def test_allocate_refuses_another_carriers_invoice(site: Path) -> None:
    _facility_id, invoice_id, payment_id, other = two_carriers(site)
    before = outstanding(site, invoice_id)

    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )

    assert status == 1
    assert other in err
    assert outstanding(site, invoice_id) == before


def test_spread_leaves_another_carriers_invoice_alone(site: Path) -> None:
    _facility_id, invoice_id, payment_id, _other = two_carriers(site)
    before = outstanding(site, invoice_id)

    status, _out, err = cli(site, "payment", "spread", "--id", payment_id)

    # The receipt's own carrier has nothing open, so there is nothing to spread and the
    # refusal says so instead of quietly settling somebody else's bill.
    assert status == 1
    assert "no open invoice" in err
    assert outstanding(site, invoice_id) == before


def test_settle_does_not_spend_another_carriers_money(site: Path) -> None:
    _facility_id, invoice_id, _payment_id, _other = two_carriers(site)
    before = outstanding(site, invoice_id)

    status, _, err = cli(site, "payment", "settle", "--invoice", invoice_id)

    assert status == 1
    assert "no money on account" in err
    assert outstanding(site, invoice_id) == before
    assert outstanding(site, invoice_id) == before


def test_invoice_pay_records_money_under_the_invoices_own_carrier(site: Path) -> None:
    _facility_id, invoice_id, _payment_id, other = two_carriers(site)
    before = outstanding(site, invoice_id)

    status, out, err = cli(
        site, "--json", "invoice", "pay", "--id", invoice_id, "--amount", "10.00"
    )

    assert status == 0, err
    receipt = json.loads(out)
    assert receipt["carrier_id"] != other
    assert outstanding(site, invoice_id) == before - 1000


def test_the_receipt_keeps_its_money_on_account(site: Path) -> None:
    _facility_id, invoice_id, payment_id, _other = two_carriers(site)
    cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )

    status, out, err = cli(site, "--json", "payment", "show", "--id", payment_id)
    assert status == 0, err
    payload = json.loads(out)
    assert payload["amount_cents"] == 6000
    assert payload.get("applied_cents", 0) == 0
    assert payload.get("unapplied_cents", 6000) == 6000
