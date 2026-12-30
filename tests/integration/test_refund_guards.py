"""Money goes back only as far as it came in, and only from money nobody has spent.

A refund is the one movement that takes money out of the site, so the amount has to be
bounded twice: by what the receipt still holds after everything applied to invoices, and by
the fact that money already spent on a bill is not the receipt's to send back. These pin
both bounds and check the receipt keeps every figure it had when a refund is refused.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def received(site: Path, facility_id: str, carrier_id: str, amount: str) -> str:
    """Money on account, before anything is applied to it."""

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
        "REF-1",
        "--received-at",
        "2026-03-06T10:00:00",
    )
    assert status == 0, err
    return json.loads(out)["id"]


def figures(site: Path, payment_id: str) -> dict[str, object]:
    """What the receipt says about itself."""

    status, out, err = cli(site, "--json", "payment", "show", "--id", payment_id)
    assert status == 0, err
    return json.loads(out)


def test_a_refund_above_the_receipt_is_refused(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    payment_id = received(site, facility_id, carrier_id, "20.00")
    before = figures(site, payment_id)

    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "30.00", "--reason", "back"
    )

    assert status == 1
    assert "cannot be sent back" in err
    assert figures(site, payment_id) == before


def test_a_second_refund_cannot_take_the_same_money_twice(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    payment_id = received(site, facility_id, carrier_id, "20.00")
    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "20.00", "--reason", "back"
    )
    assert status == 0, err

    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "20.00", "--reason", "back"
    )

    assert status == 1
    assert "cannot be sent back" in err


def test_money_spent_on_a_bill_is_not_the_receipts_to_refund(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, facility_id, carrier_id, "50.00")
    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "50.00",
    )
    assert status == 0, err

    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "50.00", "--reason", "back"
    )

    assert status == 1
    assert "cannot be sent back" in err


def test_a_refund_of_the_unapplied_part_is_allowed(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, facility_id, carrier_id, "50.00")
    cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
    )

    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "30.00", "--reason", "back"
    )

    assert status == 0, err
    assert figures(site, payment_id)["amount_cents"] == 5000


def test_a_refund_leaves_the_money_check_clean(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    payment_id = received(site, facility_id, carrier_id, "20.00")
    cli(site, "refund", "create", "--payment", payment_id, "--amount", "20.00", "--reason", "back")

    status, out, err = cli(site, "--json", "money", "check")

    assert status == 0, err
    assert json.loads(out)["problems"] == 0


def test_a_refund_of_unapplied_money_cannot_be_dated_in_the_future(site: Path) -> None:
    """The day the money went back is one rule, whichever refund path is used.

    Money sent back from a receipt's remainder moves cash exactly like money sent back from
    an invoice, so it is dated by the same rule: a date that has not happened yet is refused
    rather than leaving the cash report with money leaving before it left.
    """

    facility_id, carrier_id, _invoice_id = billable_site(site)
    payment_id = received(site, facility_id, carrier_id, "20.00")
    before = figures(site, payment_id)

    status, _, err = cli(
        site,
        "refund",
        "create",
        "--payment",
        payment_id,
        "--amount",
        "5.00",
        "--reason",
        "back",
        "--refunded-at",
        "2099-01-01T00:00:00",
    )

    assert status == 1
    assert "has not happened yet" in err
    assert figures(site, payment_id) == before
