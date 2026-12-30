"""The credit sheets: the notes as the page a site files with the bills.

`credit list --out` puts the notes on paper, with the tax part and any take-back. These run it
through the real parser and check the heading says what the list was filtered to.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def test_the_credit_notes_can_be_written_as_a_sheet(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late door"
    )
    assert status == 0, err
    sheet = tmp_path / "credits.txt"

    status, out, err = cli(site, "credit", "list", "--facility", facility_id, "--out", str(sheet))

    assert status == 0, err
    written = sheet.read_text(encoding="utf-8")
    assert "CREDIT NOTES" in written
    assert "NORTH-2026-00001" in written
    assert "late door" in written
    assert "Credited in all" in written
    assert "wrote the credit notes" in out


def test_the_credit_sheet_says_what_it_was_filtered_to(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    cli(site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late")
    sheet = tmp_path / "credits.txt"

    status, _out, err = cli(
        site,
        "credit",
        "list",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--out",
        str(sheet),
    )

    assert status == 0, err
    written = sheet.read_text(encoding="utf-8")
    assert "Showing" in written
    assert "ACME" in written


def test_the_list_can_show_only_the_notes_taken_back(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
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
        "kept",
    )
    assert status == 0, err
    kept = json.loads(out)["id"]
    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "taken back",
    )
    assert status == 0, err
    reversed_id = json.loads(out)["id"]
    status, _, err = cli(
        site, "credit", "reverse", "--id", reversed_id, "--reason", "wrong carrier"
    )
    assert status == 0, err

    _, everything, _ = cli(site, "--json", "credit", "list", "--facility", facility_id)
    assert len(json.loads(everything)) == 2

    _, taken_back, _ = cli(
        site, "--json", "credit", "list", "--facility", facility_id, "--reversed"
    )
    rows = json.loads(taken_back)
    assert [row["id"] for row in rows] == [reversed_id]
    assert rows[0]["id"] != kept

    target = tmp_path / "reversed.txt"
    status, _, err = cli(
        site, "credit", "list", "--facility", facility_id, "--reversed", "--out", str(target)
    )
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "taken back" in text
    assert "kept" not in text


def test_the_filter_is_refused_on_a_rollup(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site, "credit", "list", "--facility", facility_id, "--reversed", "--by-month"
    )
    assert status != 0
    assert "--reversed with the plain list" in err
