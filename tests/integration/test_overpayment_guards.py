"""More money than the bill can take, or more than the receipt holds, is refused.

Over-payment is the quiet kind of money bug: the invoice shows paid, the receipt shows
nothing left, and the difference disappears from both. These pin every place a number can
be too big - allocating more than the invoice still owes, allocating more than the receipt
holds, paying an invoice past its remainder, and crediting more than is left to credit -
and check that a refused attempt leaves every figure where it was.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def bill(site: Path) -> tuple[str, str, str]:
    """A facility, its carrier and one issued invoice."""

    return billable_site(site)


def figures(site: Path, invoice_id: str) -> dict[str, object]:
    """What the invoice says it is owed, and what it has taken."""

    return json.loads(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])


def receipt(site: Path, facility_id: str, carrier_id: str, amount: str) -> str:
    """Money on account, with nothing applied to it yet."""

    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        amount,
        "--reference",
        "OVER-1",
        "--received-at",
        "2026-03-06T10:00:00",
    )
    assert status == 0, err
    return json.loads(out)["id"]


def test_allocating_more_than_the_invoice_owes_is_refused(site: Path) -> None:
    facility_id, carrier_id, invoice_id = bill(site)
    payment_id = receipt(site, facility_id, carrier_id, "500.00")
    before = figures(site, invoice_id)

    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "60.00",
    )

    assert status == 1
    assert "outstanding" in err
    assert figures(site, invoice_id) == before


def test_allocating_more_than_the_receipt_holds_is_refused(site: Path) -> None:
    facility_id, carrier_id, invoice_id = bill(site)
    payment_id = receipt(site, facility_id, carrier_id, "10.00")
    before = figures(site, invoice_id)

    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "30.00",
    )

    assert status == 1
    assert figures(site, invoice_id) == before
    status, out, err = cli(site, "--json", "payment", "show", "--id", payment_id)
    assert status == 0, err
    assert json.loads(out).get("applied_cents", 0) == 0


def test_paying_past_the_remainder_is_refused(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = bill(site)
    before = figures(site, invoice_id)

    status, _, _err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "999.00")

    assert status != 0
    assert figures(site, invoice_id) == before


def test_crediting_more_than_is_left_is_refused(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = bill(site)
    before = figures(site, invoice_id)

    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "900.00", "--reason", "rate"
    )

    assert status == 1
    assert "left to credit" in err
    assert figures(site, invoice_id) == before


def test_a_second_credit_cannot_go_past_what_the_first_left(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = bill(site)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "40.00", "--reason", "rate"
    )
    assert status == 0, err
    after_first = figures(site, invoice_id)

    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "40.00", "--reason", "rate"
    )

    assert status == 1
    assert figures(site, invoice_id) == after_first


def test_the_refused_attempts_leave_the_money_check_clean(site: Path) -> None:
    facility_id, carrier_id, invoice_id = bill(site)
    payment_id = receipt(site, facility_id, carrier_id, "10.00")
    for arguments in (
        ("payment", "allocate", "--id", payment_id, "--invoice", invoice_id, "--amount", "999.00"),
        ("invoice", "pay", "--id", invoice_id, "--amount", "999.00"),
        ("credit", "add", "--invoice", invoice_id, "--amount", "999.00", "--reason", "rate"),
    ):
        cli(site, *arguments)

    status, out, err = cli(site, "--json", "money", "check")

    assert status == 0, err
    assert json.loads(out)["problems"] == 0
