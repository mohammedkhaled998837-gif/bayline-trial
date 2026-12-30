"""The credit roll-ups as pages: month by month, and per carrier.

`credit list --by-month` and `--by-carrier` printed a table, and `--export` wrote CSV, but
there was no page to file with the books. These run both cuts with `--out` and check the page
says what the table says: the notes, the tax part, and the take-backs that cost the site
nothing in the end.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli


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


def page_of(site: Path, target: Path, *arguments: str) -> str:
    """Run `credit list` with `--out` and return the page it wrote."""

    status, _, err = cli(site, "credit", "list", *arguments, "--out", str(target))
    assert status == 0, err
    return target.read_text(encoding="utf-8")


def test_the_month_page_adds_the_notes_up(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "10.00")
    add_credit(site, invoice_id, "2.50", reason="courtesy")

    text = page_of(site, tmp_path / "months.txt", "--facility", facility_id, "--by-month")
    assert "CREDIT NOTES BY MONTH" in text
    assert "North Yard (NORTH)" in text
    assert "2 notes" in text
    assert "$12.50" in text
    assert "Credited in the window" in text
    assert "Net of take-backs" in text


def test_the_month_page_counts_a_note_that_was_taken_back(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    note_id = add_credit(site, invoice_id, "10.00")
    status, _, err = cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong carrier")
    assert status == 0, err

    text = page_of(site, tmp_path / "months.txt", "--facility", facility_id, "--by-month")
    assert "taken back (1)" in text
    assert "$10.00" in text
    assert "$0.00" in text, "the net after the take-back"


def test_the_carrier_page_names_who_keeps_getting_the_money_back(
    site: Path, tmp_path: Path
) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    add_carrier(site, code="OTHER")
    add_credit(site, invoice_id, "4.00")

    text = page_of(site, tmp_path / "carriers.txt", "--facility", facility_id, "--by-carrier")
    assert "CREDIT NOTES BY CARRIER" in text
    assert "ACME" in text
    assert "1 notes" in text
    assert "$4.00" in text


def test_the_page_says_what_it_was_filtered_to(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "6.00")

    text = page_of(
        site, tmp_path / "one.txt", "--facility", facility_id, "--by-month", "--carrier", carrier_id
    )
    assert "Showing" in text
    assert "ACME" in text


def test_an_empty_window_says_so_rather_than_printing_a_bare_table(
    site: Path, tmp_path: Path
) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    text = page_of(site, tmp_path / "empty.txt", "--facility", facility_id, "--by-carrier")
    assert "no credit note was raised in this window" in text


def test_the_page_and_the_table_agree_on_the_total(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "10.00")
    add_credit(site, invoice_id, "5.50")

    text = page_of(site, tmp_path / "months.txt", "--facility", facility_id, "--by-month")
    _, out, _ = cli(site, "--json", "credit", "list", "--facility", facility_id, "--by-month")
    (month,) = json.loads(out)
    assert month["notes"] == 2
    assert f"{month['credited_cents'] // 100}.{month['credited_cents'] % 100:02d}" in text
    assert f"${month['tax_cents'] // 100}.{month['tax_cents'] % 100:02d}" in text
