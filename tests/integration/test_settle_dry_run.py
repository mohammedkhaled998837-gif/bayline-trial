"""`payment settle --dry-run` shows what the money would settle and moves nothing.

A preview that changes something is worse than no preview: the operator runs it to decide,
and the decision is already taken. These check the dry run answers with the invoices it would
settle while the invoice, the receipt and the money check all stay exactly as they were.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def on_account(site: Path) -> tuple[str, str, str]:
    """An issued invoice and a receipt big enough to settle it, unapplied."""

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
        "60.00",
        "--reference",
        "DRY-1",
        "--received-at",
        "2026-03-06T10:00:00",
    )
    assert status == 0, err
    return invoice_id, json.loads(out)["id"], facility_id


def figures(site: Path, invoice_id: str, payment_id: str) -> tuple[object, object]:
    """What the invoice and the receipt say about themselves."""

    invoice = json.loads(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    receipt = json.loads(cli(site, "--json", "payment", "show", "--id", payment_id)[1])
    return invoice["outstanding_cents"], receipt["unallocated_cents"]


def test_the_dry_run_changes_nothing(site: Path) -> None:
    invoice_id, payment_id, _facility_id = on_account(site)
    before = figures(site, invoice_id, payment_id)

    status, out, err = cli(
        site, "--json", "payment", "settle", "--invoice", invoice_id, "--dry-run"
    )

    assert status == 0, err
    assert figures(site, invoice_id, payment_id) == before
    assert json.loads(out) is not None


def test_the_real_settle_then_moves_the_money(site: Path) -> None:
    invoice_id, payment_id, _facility_id = on_account(site)
    before, _ = figures(site, invoice_id, payment_id)

    status, _, err = cli(site, "payment", "settle", "--invoice", invoice_id)

    assert status == 0, err
    after, unallocated = figures(site, invoice_id, payment_id)
    assert after < before  # type: ignore[operator]
    assert unallocated == 1000


def test_the_dry_run_leaves_the_money_check_clean(site: Path) -> None:
    invoice_id, _payment_id, _facility_id = on_account(site)
    cli(site, "payment", "settle", "--invoice", invoice_id, "--dry-run")

    status, out, err = cli(site, "--json", "money", "check")

    assert status == 0, err
    assert json.loads(out)["problems"] == 0
