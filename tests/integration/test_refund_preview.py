"""Sending money back, previewed with what it leaves behind.

A refund either reopens a bill or hands back money the site was holding, and the old preview
said only how much would go out. These check the preview now says which of the two it is, and
that the figures it quotes are the ones the screens show after the real refund.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def paid_invoice(site: Path) -> tuple[str, str, str]:
    """A site whose only bill has been paid in full."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err
    return facility_id, carrier_id, invoice_id


def preview(site: Path, *arguments: str) -> tuple[int, str, str]:
    """Run the refund preview."""

    return cli(site, "--json", "refund", "create", *arguments, "--dry-run")


def test_the_preview_says_the_invoice_would_owe_again(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = paid_invoice(site)

    status, out, err = preview(
        site, "--invoice", invoice_id, "--amount", "20.00", "--reason", "overcharged"
    )
    assert status == 0, err
    plan = json.loads(out)
    assert plan["amount_cents"] == 2000
    assert plan["owed_after_cents"] == 2000
    assert plan["reopens"] is True
    assert plan["invoice"].startswith("NORTH-2026-")


def test_the_preview_says_what_a_receipt_would_still_hold(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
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
        "30.00",
        "--reference",
        "CHK-1",
    )
    assert status == 0, err
    payment_id = json.loads(out)["id"]

    status, out, err = preview(
        site, "--payment", payment_id, "--amount", "10.00", "--reason", "deposit back"
    )
    assert status == 0, err
    plan = json.loads(out)
    assert plan["receipt_left_after_cents"] == 2000
    assert plan["invoice"] is None
    assert plan["reopens"] is False


def test_the_preview_writes_nothing(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = paid_invoice(site)

    status, _, err = preview(
        site, "--invoice", invoice_id, "--amount", "20.00", "--reason", "overcharged"
    )
    assert status == 0, err
    _, listed, _ = cli(site, "--json", "refund", "list", "--invoice", invoice_id)
    assert json.loads(listed) == []
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["status"] == "paid"


def test_the_preview_matches_what_the_refund_leaves(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = paid_invoice(site)

    status, out, err = preview(
        site, "--invoice", invoice_id, "--amount", "15.00", "--reason", "overcharged"
    )
    assert status == 0, err
    planned = json.loads(out)["owed_after_cents"]

    status, _, err = cli(
        site,
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "15.00",
        "--reason",
        "overcharged",
    )
    assert status == 0, err
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["outstanding_cents"] == planned
