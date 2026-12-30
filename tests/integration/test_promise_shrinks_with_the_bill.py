"""A promised bill that shrinks under the promise.

A credit, a receipt or a write-off can leave the promise asking for more than the bill still
owes, and that is the promise working: the carrier paid early, or the site gave part of the
bill up. The money check reads the bill's own total, so none of those flows is a finding.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def _promised(site: Path, invoice_id: str) -> None:
    status, _out, err = cli(
        site, "invoice", "promise", "--id", invoice_id, "--amount", "50.00", "--for", "2030-01-15"
    )
    assert status == 0, err


def test_a_credit_under_a_promise_leaves_the_books_agreeing(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promised(site, invoice_id)

    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "30.00", "--reason", "late door"
    )

    assert status == 0, err
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]


def test_an_early_receipt_under_a_promise_leaves_the_books_agreeing(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promised(site, invoice_id)

    status, _out, err = cli(
        site, "invoice", "pay", "--id", invoice_id, "--amount", "20.00", "--reference", "EARLY-1"
    )

    assert status == 0, err
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]


def test_a_write_off_under_a_promise_leaves_the_books_agreeing(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promised(site, invoice_id)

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
    assert payload(cli(site, "--json", "money", "check")[1])["problems"] == 0  # type: ignore[index]
