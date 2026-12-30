"""One written-off bill, and every command that could put money back on it.

A write-off is a decision: the site stopped carrying that part of the debt. Each of the other
commands - a credit, a receipt, an allocation, a void - would put money back on the bill and
leave the carrier statement closing below zero. This walks all of them on one bill, then asks
the money check whether the books agree.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, statement_for
from tests.support import payload


def _written_off(site: Path) -> tuple[str, str, str]:
    facility_id, carrier_id, invoice_id = billable_site(site)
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
    return facility_id, carrier_id, invoice_id


def test_every_way_of_putting_money_back_on_a_written_off_bill_is_refused(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = _written_off(site)

    refused = [
        cli(site, "credit", "add", "--invoice", invoice_id, "--amount", "40.00", "--reason", "x"),
        cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00"),
        cli(site, "invoice", "void", "--id", invoice_id),
        cli(
            site,
            "invoice",
            "write-off",
            "--id",
            invoice_id,
            "--amount",
            "40.00",
            "--reason",
            "again",
        ),
    ]

    assert [status for status, _out, _err in refused] == [1, 1, 1, 1]


def test_the_books_still_agree_after_all_of_those_refusals(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = _written_off(site)

    cli(site, "credit", "add", "--invoice", invoice_id, "--amount", "40.00", "--reason", "x")
    cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    cli(site, "invoice", "void", "--id", invoice_id)

    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == 3000  # type: ignore[index]
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]
