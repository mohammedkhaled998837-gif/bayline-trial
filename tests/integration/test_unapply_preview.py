"""Taking money back off an invoice, previewed before it is taken.

`payment unapply` reopens an invoice that the receipt had closed, which is the part people are
surprised by. These run `--dry-run` and check it writes nothing, that the balance it predicts is
the balance the invoice shows after the real take-back, and that it refuses what the write
refuses.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def applied(site: Path, carrier_id: str, facility_id: str, invoice_id: str, amount: str) -> str:
    """Receive a cheque and apply all of it to the invoice, returning the receipt id."""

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
        "CHK-1",
    )
    assert status == 0, err
    payment_id = json.loads(out)["id"]
    status, _, err = cli(
        site, "payment", "allocate", "--id", payment_id, "--invoice", invoice_id, "--amount", amount
    )
    assert status == 0, err
    return payment_id


def preview(site: Path, payment_id: str, invoice_id: str, amount: str) -> tuple[int, str, str]:
    """Run the take-back preview."""

    return cli(
        site,
        "--json",
        "payment",
        "unapply",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        amount,
        "--reason",
        "wrong bill",
        "--dry-run",
    )


def test_the_preview_says_what_the_invoice_would_owe(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = applied(site, carrier_id, facility_id, invoice_id, "50.00")

    status, out, err = preview(site, payment_id, invoice_id, "20.00")
    assert status == 0, err
    plan = json.loads(out)
    assert plan["amount_cents"] == 2000
    assert plan["owed_after_cents"] == 2000
    assert plan["reopens"] is True


def test_the_preview_writes_nothing(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = applied(site, carrier_id, facility_id, invoice_id, "50.00")

    status, _, err = preview(site, payment_id, invoice_id, "20.00")
    assert status == 0, err
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["status"] == "paid"
    assert json.loads(shown)["outstanding_cents"] == 0


def test_the_preview_matches_what_the_take_back_does(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = applied(site, carrier_id, facility_id, invoice_id, "50.00")

    status, out, err = preview(site, payment_id, invoice_id, "20.00")
    assert status == 0, err
    planned = json.loads(out)["owed_after_cents"]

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
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["status"] == "issued"
    assert json.loads(shown)["outstanding_cents"] == planned


def test_the_preview_refuses_more_than_was_applied(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = applied(site, carrier_id, facility_id, invoice_id, "20.00")

    status, out, _ = preview(site, payment_id, invoice_id, "30.00")
    assert status != 0
    assert json.loads(out)["code"] == "E_CONFLICT"
