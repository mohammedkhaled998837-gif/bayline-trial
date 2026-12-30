"""Crediting a bill the site already gave up part of.

The write-off is money the site stopped carrying, so it is not there to credit: a note for
what was written off would leave the carrier statement closing below zero and the invoice
owing nothing. The credit command refuses it, and the money check names a stored row of that
shape for the backfill that skipped the rule.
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


def test_a_credit_cannot_pass_what_is_left_after_a_write_off(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _write_off(site, invoice_id)

    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "40.00", "--reason", "late door"
    )

    assert status == 1
    assert "left to credit" in err


def test_a_credit_inside_what_is_left_goes_through(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    _write_off(site, invoice_id)

    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "30.00", "--reason", "late door"
    )

    assert status == 0, err
    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == 0  # type: ignore[index]
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]
