"""Applying part of a receipt, previewed before it is written.

`payment allocate` moves money between a receipt and an invoice, and the bookkeeper doing it by
hand wants to see what it does first. These run `--dry-run` and check it changes nothing, that it
reports the balance the invoice screen reports afterwards, and that it refuses exactly what the
write refuses.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def received(site: Path, carrier_id: str, facility_id: str, amount: str) -> str:
    """Record a receipt with no bill attached, and return its identifier."""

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
    return json.loads(out)["id"]


def preview(site: Path, payment_id: str, invoice_id: str, amount: str) -> tuple[int, str, str]:
    """Run the allocation preview."""

    return cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        amount,
        "--dry-run",
    )


def test_the_preview_says_what_would_be_left(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, carrier_id, facility_id, "20.00")

    status, out, err = preview(site, payment_id, invoice_id, "20.00")
    assert status == 0, err
    plan = json.loads(out)
    assert plan["amount_cents"] == 2000
    assert plan["owed_after_cents"] == 3000
    assert plan["settles"] is False
    assert plan["receipt_left_after_cents"] == 0


def test_the_preview_writes_nothing(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, carrier_id, facility_id, "50.00")

    status, _, err = preview(site, payment_id, invoice_id, "50.00")
    assert status == 0, err
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["outstanding_cents"] == 5000
    _, receipt, _ = cli(site, "--json", "payment", "show", "--id", payment_id)
    assert json.loads(receipt)["unallocated_cents"] == 5000


def test_the_preview_says_when_it_would_close_the_invoice(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, carrier_id, facility_id, "50.00")

    status, out, err = preview(site, payment_id, invoice_id, "50.00")
    assert status == 0, err
    plan = json.loads(out)
    assert plan["settles"] is True
    assert plan["owed_after_cents"] == 0


def test_the_preview_refuses_what_the_write_refuses(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, carrier_id, facility_id, "10.00")

    status, out, _ = preview(site, payment_id, invoice_id, "20.00")
    assert status != 0
    assert json.loads(out)["code"] == "E_CONFLICT"
    assert "cannot be applied" in json.loads(out)["message"]

    status, _, err = preview(site, payment_id, invoice_id, "5.00")
    assert status == 0, err


def test_the_preview_reads_the_same_balance_the_screen_does(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    payment_id = received(site, carrier_id, facility_id, "20.00")
    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )
    assert status == 0, err

    status, out, err = preview(site, payment_id, invoice_id, "5.00")
    assert status == 0, err
    plan = json.loads(out)
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    owed = json.loads(shown)["outstanding_cents"]
    assert plan["owed_after_cents"] == owed - 500
