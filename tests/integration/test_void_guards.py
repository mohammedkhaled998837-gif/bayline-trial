"""A bill that has been paid, credited or disputed cannot be voided out from under it.

Voiding is how a site takes back an invoice it raised in error, and it is the one edit that
can strand money: a receipt applied to a voided bill has nothing to sit against, and a credit
note on one credits a document that no longer exists. These pin the refusals and check the
invoice keeps every figure it had.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def figures(site: Path, invoice_id: str) -> dict[str, object]:
    """Everything the invoice says about itself."""

    return json.loads(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])


def test_an_invoice_with_money_applied_cannot_be_voided(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "20.00")
    assert status == 0, err
    before = figures(site, invoice_id)

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 1
    assert "applied" in err
    assert figures(site, invoice_id) == before


def test_an_invoice_nothing_has_touched_can_be_voided(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 0, err
    assert figures(site, invoice_id)["status"] == "void"


def test_a_voided_invoice_is_not_credited(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "void", "--id", invoice_id)

    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "10.00", "--reason", "rate"
    )

    assert status == 1
    assert "void" in err


def test_a_voided_invoice_takes_no_more_money(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "void", "--id", invoice_id)

    status, _, _err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00")

    assert status != 0
    assert figures(site, invoice_id)["outstanding_cents"] == 0


def test_a_voided_invoice_leaves_the_money_check_clean(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "void", "--id", invoice_id)

    status, out, err = cli(site, "--json", "money", "check")

    assert status == 0, err
    assert json.loads(out)["problems"] == 0
