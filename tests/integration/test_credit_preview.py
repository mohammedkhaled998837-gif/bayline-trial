"""Raising a credit note, previewed before the note exists.

A credit note is money the site will not collect, and it carries a tax part the site claims
back. These run `credit add --dry-run` and check it writes nothing, that the balance and the tax
part it quotes are the ones the real note produces, and that it refuses what the write refuses.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def preview(
    site: Path, invoice_id: str, amount: str, reason: str = "late door"
) -> tuple[int, str, str]:
    """Run the credit preview."""

    return cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        amount,
        "--reason",
        reason,
        "--dry-run",
    )


def test_the_preview_says_what_would_be_left(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, err = preview(site, invoice_id, "10.00")
    assert status == 0, err
    plan = json.loads(out)
    assert plan["amount_cents"] == 1000
    assert plan["owed_after_cents"] == 4000
    assert plan["reopens"] is False


def test_the_preview_writes_no_note(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = preview(site, invoice_id, "10.00")
    assert status == 0, err
    _, listed, _ = cli(site, "--json", "credit", "list", "--facility", facility_id)
    assert json.loads(listed) == []
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["outstanding_cents"] == 5000


def test_the_preview_quotes_the_tax_part_the_note_will_carry(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "invoice",
        "draft",
        "--facility",
        _facility_id,
        "--carrier",
        _carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--tax-bps",
        "1500",
    )
    assert status in (0, 1)

    status, out, err = preview(site, invoice_id, "10.00")
    assert status == 0, err
    planned = json.loads(out)["tax_cents"]

    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "late door",
    )
    assert status == 0, err
    assert json.loads(out)["tax_cents"] == planned


def test_the_preview_matches_the_balance_the_note_leaves(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, err = preview(site, invoice_id, "12.50")
    assert status == 0, err
    planned = json.loads(out)["owed_after_cents"]

    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "12.50", "--reason", "late door"
    )
    assert status == 0, err
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["outstanding_cents"] == planned


def test_the_preview_refuses_more_than_the_invoice_can_absorb(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, _ = preview(site, invoice_id, "60.00")
    assert status != 0
    assert json.loads(out)["code"].startswith("E_")
