"""Voiding a bill that carries a write-off.

Left alone, the pair leaves the carrier statement closing at minus what the site gave up on
and the money check naming three findings about one invoice. The void refuses instead, and
says which command takes the decision back.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, statement_for
from tests.support import payload


def _write_off(site: Path, invoice_id: str) -> None:
    status, _out, err = cli(
        site,
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "carrier dissolved",
    )
    assert status == 0, err


def test_a_bill_with_a_write_off_cannot_be_voided(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _write_off(site, invoice_id)

    status, _out, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 1
    assert "take the write-off back" in err


def test_the_void_goes_through_once_the_write_off_is_taken_back(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "carrier dissolved",
    )
    assert status == 0, err
    write_off_id = payload(out)["id"]
    status, _out, err = cli(
        site, "invoice", "write-off-reverse", "--id", write_off_id, "--reason", "carrier is alive"
    )
    assert status == 0, err

    status, _out, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 0, err
    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == 0  # type: ignore[index]
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]
