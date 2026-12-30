"""Recording money against an invoice, previewed before it lands.

`invoice pay` with no amount means "pay it off", which is a decision made on the site's behalf.
These run `--dry-run` and check it writes nothing, that the bare form quotes the figure the real
command would take, and that a part payment leaves the balance the screen shows afterwards.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def preview(site: Path, invoice_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the payment preview."""

    return cli(site, "--json", "invoice", "pay", "--id", invoice_id, *arguments, "--dry-run")


def test_the_bare_form_quotes_what_would_pay_it_off(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, err = preview(site, invoice_id)
    assert status == 0, err
    plan = json.loads(out)
    assert plan["amount_cents"] == 5000
    assert plan["owed_after_cents"] == 0
    assert plan["settles"] is True


def test_a_part_payment_leaves_the_balance_the_screen_shows(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, err = preview(site, invoice_id, "--amount", "20.00")
    assert status == 0, err
    plan = json.loads(out)
    assert plan["owed_after_cents"] == 3000
    assert plan["settles"] is False

    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "20.00")
    assert status == 0, err
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert json.loads(shown)["outstanding_cents"] == plan["owed_after_cents"]


def test_the_preview_records_nothing(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = preview(site, invoice_id)
    assert status == 0, err
    _, shown, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    payload = json.loads(shown)
    assert payload["status"] == "issued"
    assert payload["outstanding_cents"] == 5000


def test_the_preview_refuses_more_than_the_invoice_owes(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, _ = preview(site, invoice_id, "--amount", "80.00")
    assert status != 0
    assert json.loads(out)["code"].startswith("E_")
