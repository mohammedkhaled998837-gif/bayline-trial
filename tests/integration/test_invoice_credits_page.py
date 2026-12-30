"""The credits against one invoice, as the page a site sends when a carrier asks.

A carrier's question is "why did this bill drop?", and the answer is the notes and what is
left. These run `credit for-invoice --out` and check the page carries the notes, the tax part,
the take-backs and the balance the invoice screen shows.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def add_credit(site: Path, invoice_id: str, amount: str, *, reason: str = "late door") -> str:
    """Raise one credit note against an invoice and return its identifier."""

    status, out, err = cli(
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
    )
    assert status == 0, err
    return json.loads(out)["id"]


def page_for(site: Path, invoice_id: str, target: Path) -> str:
    """Write the credits against one invoice and return the page."""

    status, _, err = cli(
        site, "credit", "for-invoice", "--invoice", invoice_id, "--out", str(target)
    )
    assert status == 0, err
    return target.read_text(encoding="utf-8")


def test_the_page_names_the_bill_and_what_is_left(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "10.00")

    text = page_for(site, invoice_id, tmp_path / "credits.txt")
    assert "CREDITS AGAINST ONE INVOICE" in text
    assert "Invoice" in text and "NORTH-2026-" in text
    assert "Carrier" in text and "ACME" in text
    assert "Billed" in text and "$50.00" in text
    assert "$10.00" in text
    assert "Still owed" in text and "$40.00" in text


def test_the_balance_on_the_page_is_the_balance_the_invoice_shows(
    site: Path, tmp_path: Path
) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "12.50")
    add_credit(site, invoice_id, "7.50", reason="courtesy")

    text = page_for(site, invoice_id, tmp_path / "credits.txt")
    _, out, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    shown = json.loads(out)
    owed = shown["outstanding_cents"]
    assert f"${owed // 100}.{owed % 100:02d}" in text
    assert "$30.00" in text


def test_a_note_that_was_taken_back_stays_on_the_page(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    note_id = add_credit(site, invoice_id, "10.00")
    status, _, err = cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong carrier")
    assert status == 0, err

    text = page_for(site, invoice_id, tmp_path / "credits.txt")
    assert "taken back" in text
    assert "$50.00" in text, "the invoice owes its whole bill again"


def test_an_invoice_with_nothing_credited_says_so(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    text = page_for(site, invoice_id, tmp_path / "credits.txt")
    assert "nothing has been credited against this invoice" in text
    assert "Still owed" in text and "$50.00" in text
