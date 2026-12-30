"""Taking money back off an invoice cannot take more than was put on it.

`payment unapply` is how a site fixes an allocation that went to the wrong bill, so it is the
one command that walks money backwards. These pin the two bounds: what the invoice actually
holds from this receipt, and what the receipt has left to give.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def paid(site: Path) -> tuple[str, str]:
    """An invoice with twenty pounds of a fifty pound receipt applied to it."""

    facility_id, carrier_id, invoice_id = billable_site(site)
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
        "50.00",
        "--reference",
        "UNAPPLY-1",
        "--received-at",
        "2026-03-06T10:00:00",
    )
    assert status == 0, err
    payment_id = json.loads(out)["id"]
    status, _, err = cli(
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
    assert status == 0, err
    return invoice_id, payment_id


def owed(site: Path, invoice_id: str) -> int:
    """What the invoice still owes."""

    return int(
        json.loads(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])[
            "outstanding_cents"
        ]
    )


def test_unapplying_more_than_was_applied_is_refused(site: Path) -> None:
    invoice_id, payment_id = paid(site)
    before = owed(site, invoice_id)

    status, _, _err = cli(
        site,
        "payment",
        "unapply",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "30.00",
        "--reason",
        "wrong bill",
    )

    assert status != 0
    assert owed(site, invoice_id) == before


def test_unapplying_what_was_applied_puts_the_money_back(site: Path) -> None:
    invoice_id, payment_id = paid(site)

    status, _, err = cli(
        site,
        "payment",
        "unapply",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "wrong bill",
    )

    assert status == 0, err
    assert owed(site, invoice_id) == 5000
    status, out, err = cli(site, "--json", "payment", "show", "--id", payment_id)
    assert status == 0, err
    assert json.loads(out)["unallocated_cents"] == 5000


def test_unapplying_twice_is_refused_the_second_time(site: Path) -> None:
    invoice_id, payment_id = paid(site)
    status, _, err = cli(
        site,
        "payment",
        "unapply",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "wrong bill",
    )
    assert status == 0, err

    status, _, _err = cli(
        site,
        "payment",
        "unapply",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "wrong bill",
    )

    assert status != 0
    assert owed(site, invoice_id) == 5000


def test_the_unapplied_money_can_be_refunded_afterwards(site: Path) -> None:
    invoice_id, payment_id = paid(site)
    cli(
        site,
        "payment",
        "unapply",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "wrong bill",
    )

    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "50.00", "--reason", "back"
    )

    assert status == 0, err
