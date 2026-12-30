"""Taking a write-off back on a bill that was settled on the smaller balance.

Write off 20.00 of a 50.00 bill, pay the 30.00 that is left, then take the write-off back:
the bill owes 20.00 again. Left at paid, that money is owed and no report can see it, which
is what the money check names.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, statement_for
from tests.support import payload


def _written_off_and_paid(site: Path) -> tuple[str, str, str]:
    """One bill written part off and settled on what was left."""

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
    status, _out, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "30.00")
    assert status == 0, err
    return carrier_id, invoice_id, str(payload(out)["id"])


def test_taking_a_write_off_back_reopens_the_bill(site: Path) -> None:
    _carrier_id, invoice_id, write_off_id = _written_off_and_paid(site)

    status, _out, err = cli(
        site, "invoice", "write-off-reverse", "--id", write_off_id, "--reason", "carrier is alive"
    )

    assert status == 0, err
    shown = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert shown["status"] == "issued"  # type: ignore[index]
    assert shown["outstanding_cents"] == 2000  # type: ignore[index]


def test_the_books_agree_after_the_reversal(site: Path) -> None:
    carrier_id, _invoice_id, write_off_id = _written_off_and_paid(site)

    cli(site, "invoice", "write-off-reverse", "--id", write_off_id, "--reason", "carrier is alive")

    statement = payload(statement_for(site, carrier_id, as_json=True)[1])
    assert statement["closing_balance_cents"] == 2000  # type: ignore[index]
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]
