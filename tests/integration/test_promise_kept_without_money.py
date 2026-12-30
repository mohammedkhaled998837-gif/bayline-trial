"""A promise closed as kept on a bill that has received nothing.

`invoice promise-keep` says the carrier paid on the day it named. A bill with no receipt
applied to it has had no money arrive, so the site now believes a debt was paid on a day it
was not, and the account is chased later than it should be.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def _kept(site: Path) -> str:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "50.00",
        "--for",
        "2030-01-15",
    )
    assert status == 0, err
    status, _out, err = cli(site, "invoice", "promise-keep", "--id", str(payload(out)["id"]))
    assert status == 0, err
    return invoice_id


def test_a_promise_kept_with_no_receipt_is_named(site: Path) -> None:
    _kept(site)

    status, out, _err = cli(site, "--json", "money", "check")

    assert status == 2
    codes = {finding["code"] for finding in payload(out)["findings"]}  # type: ignore[index]
    assert "promise_kept_without_the_money" in codes


def test_a_promise_kept_after_the_money_arrived_is_not_named(site: Path) -> None:
    invoice_id = _kept(site)
    status, _out, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err

    status, out, err = cli(site, "--json", "money", "check")

    assert status == 0, err
    assert payload(out)["problems"] == 0  # type: ignore[index]
