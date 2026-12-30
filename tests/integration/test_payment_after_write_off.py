"""Paying a bill the site already gave up part of.

The written-off part is not there to pay, so a receipt for the whole bill leaves the invoice
settled and the statement closing below zero. The receipt refuses the amount above what is
left, and the money the carrier sent for the rest belongs on account, which is what the
message names.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, statement_for
from tests.support import payload


def _write_off(site: Path, invoice_id: str, amount: str = "20.00") -> None:
    status, _out, err = cli(
        site,
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        amount,
        "--reason",
        "carrier dissolved",
    )
    assert status == 0, err


def test_a_receipt_cannot_pass_what_is_left_after_a_write_off(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _write_off(site, invoice_id)

    status, _out, err = cli(
        site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00", "--reference", "TRX-1"
    )

    assert status == 1
    assert "$30.00 outstanding" in err


def test_the_receipt_for_what_is_left_closes_the_bill_cleanly(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    _write_off(site, invoice_id)

    status, _out, err = cli(
        site, "invoice", "pay", "--id", invoice_id, "--amount", "30.00", "--reference", "TRX-2"
    )

    assert status == 0, err
    assert (
        payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])["status"] == "paid"
    )
    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == 0  # type: ignore[index]
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]
