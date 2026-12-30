"""Accepting a carrier's objection, previewed before the credit is recorded.

Accepting a dispute writes a credit note, which is money the site will not collect. These run
`dispute accept --dry-run` and check it writes nothing, that it reports the balance the invoice
screen reports afterwards, and that it refuses a credit larger than what was contested.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def objection(site: Path, invoice_id: str, reason: str = "detention wrong") -> str:
    """Record one objection and return its identifier."""

    status, out, err = cli(
        site, "--json", "dispute", "open", "--invoice", invoice_id, "--reason", reason
    )
    assert status == 0, err
    return json.loads(out)["id"]


def preview(site: Path, dispute_id: str, credit: str) -> tuple[int, str, str]:
    """Run the acceptance preview."""

    return cli(
        site, "--json", "dispute", "accept", "--id", dispute_id, "--credit", credit, "--dry-run"
    )


def test_the_preview_says_what_the_invoice_would_owe(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    dispute_id = objection(site, invoice_id)

    status, out, err = preview(site, dispute_id, "10.00")
    assert status == 0, err
    plan = json.loads(out)
    assert plan["contested_cents"] == 5000
    assert plan["credit_cents"] == 1000
    assert plan["owed_after_cents"] == 4000
    assert plan["reopens"] is False


def test_the_preview_records_nothing(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    dispute_id = objection(site, invoice_id)

    status, _, err = preview(site, dispute_id, "10.00")
    assert status == 0, err
    _, out, _ = cli(site, "--json", "dispute", "list", "--invoice", invoice_id)
    (shown,) = json.loads(out)
    assert shown["status"] == "open"
    assert shown["credit_cents"] is None
    _, invoice, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(invoice)["outstanding_cents"] == 5000


def test_the_preview_refuses_more_than_was_contested(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    dispute_id = objection(site, invoice_id)

    status, out, _ = preview(site, dispute_id, "60.00")
    assert status != 0
    payload = json.loads(out)
    assert payload["code"] == "E_VALIDATION"
    assert "contested" in payload["message"]


def test_the_preview_matches_what_the_write_does(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    dispute_id = objection(site, invoice_id)

    status, out, err = preview(site, dispute_id, "12.50")
    assert status == 0, err
    planned = json.loads(out)["owed_after_cents"]

    status, _, err = cli(site, "dispute", "accept", "--id", dispute_id, "--credit", "12.50")
    assert status == 0, err
    _, invoice, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(invoice)["outstanding_cents"] == planned
