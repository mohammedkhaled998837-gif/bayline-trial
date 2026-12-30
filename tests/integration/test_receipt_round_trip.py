"""Money that arrived, exported and imported: the deposit survives the move.

A site that changes database has money on account it has to carry over, and the receipts file
is how. These take the on-account receipts out of one yard and load them into a second, and
check the second yard holds the same money - while a receipt that was applied to a bill is
refused, because its allocations are not in the file and importing it would show the site
holding money an invoice had already spent.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_facility, billable_site, cli

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def deposit(site: Path, facility_id: str, carrier_id: str, amount: str, reference: str) -> None:
    """Money on account, with no invoice to sit against."""

    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        amount,
        "--reference",
        reference,
        "--received-at",
        "2026-03-06T10:00:00",
    )
    assert status == 0, err


def payments_of(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The money the yard is holding, over the window the tests use."""

    status, out, err = cli(site, "--json", "report", "cash", "--facility", facility_id, *WINDOW)
    assert status == 0, err
    return json.loads(out)


def test_the_deposit_moves_to_a_second_yard(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    deposit(site, facility_id, carrier_id, "80.00", "DEP-1")
    target = tmp_path / "receipts.csv"
    status, _, err = cli(
        site, "export", "receipts", "--out", str(target), "--facility", facility_id, *WINDOW
    )
    assert status == 0, err

    second = add_facility(site, code="SOUTH")
    status, out, err = cli(site, "import", "receipts", "--file", str(target), "--facility", second)

    assert status == 0, err
    assert "accepted 1" in out
    (moved,) = payments_of(site, second)
    assert moved["amount_cents"] == 8000
    assert moved["unapplied_cents"] == 8000


def test_a_receipt_that_paid_a_bill_is_refused(site: Path, tmp_path: Path) -> None:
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
        "10.00",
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
        "10.00",
    )
    assert status == 0, err
    target = tmp_path / "receipts.csv"
    cli(site, "export", "receipts", "--out", str(target), "--facility", facility_id, *WINDOW)

    second = add_facility(site, code="SOUTH")
    status, out, _err = cli(site, "import", "receipts", "--file", str(target), "--facility", second)

    assert status != 0
    assert "rejected 1" in out
    assert payments_of(site, second) == []


def test_the_import_needs_the_site_it_is_loading_into(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    deposit(site, facility_id, carrier_id, "80.00", "DEP-1")
    target = tmp_path / "receipts.csv"
    cli(site, "export", "receipts", "--out", str(target), "--facility", facility_id, *WINDOW)

    status, _, err = cli(site, "import", "receipts", "--file", str(target))

    assert status == 2
    assert "--facility" in err
