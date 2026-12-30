"""Closing a month: the four pages a site files, written together with a cover.

A month close is the one job a site does the same way every month, and it used to be five
commands somebody had to remember. These run `report close` and check the folder it writes
holds the cover and the three pages, that the cover carries the same figures the reports do,
and that closing the same month twice does not nest one folder inside another.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_facility, billable_site, cli


def close_month(site: Path, facility_id: str, month: str, target: Path) -> tuple[int, str, str]:
    """Run the close for one month into a folder."""

    return cli(
        site,
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        month,
        "--out",
        str(target),
    )


def test_the_close_writes_a_cover_and_the_three_pages(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"

    status, out, err = close_month(site, facility_id, "2026-12", target)
    assert status == 0, err
    assert sorted(path.name for path in target.iterdir()) == [
        "aging.txt",
        "billed.txt",
        "cover.txt",
        "credits.txt",
        "held.txt",
    ]
    assert "5 files" in out
    assert "MONTH CLOSE" in (target / "cover.txt").read_text(encoding="utf-8")


def test_the_cover_carries_what_the_pages_carry(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"

    status, _, err = close_month(site, facility_id, "2026-12", target)
    assert status == 0, err
    cover = (target / "cover.txt").read_text(encoding="utf-8")
    assert "Still owed at the close" in cover
    assert "Money held on account" in cover
    assert "Credited in the month" in cover
    assert "Received in the month" in cover
    assert "In this folder" in cover
    assert "aging.txt" in cover and "held.txt" in cover and "credits.txt" in cover

    aging = (target / "aging.txt").read_text(encoding="utf-8")
    assert "AGEING" in aging or "AGING" in aging or "AGE" in aging


def test_the_close_answers_in_json_with_the_figures_and_the_files(
    site: Path, tmp_path: Path
) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"

    status, out, err = cli(
        site,
        "--json",
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        "2026-12",
        "--out",
        str(target),
    )
    assert status == 0, err
    payload = json.loads(out)
    assert payload["month"] == "2026-12"
    assert payload["outstanding_cents"] > 0
    assert len(payload["files"]) == 5
    assert all(Path(path).exists() for path in payload["files"])


def test_closing_the_same_month_twice_reuses_the_folder(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"

    assert close_month(site, facility_id, "2026-12", target)[0] == 0
    assert close_month(site, facility_id, "2026-12", target)[0] == 0
    assert sorted(path.name for path in target.iterdir()) == [
        "aging.txt",
        "billed.txt",
        "cover.txt",
        "credits.txt",
        "held.txt",
    ]


def test_a_month_that_is_not_a_month_is_refused_by_name(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = close_month(site, facility_id, "2026-13", tmp_path / "close")
    assert status != 0
    assert "month" in err.lower()

    status, _, err = close_month(site, facility_id, "march", tmp_path / "close")
    assert status != 0
    assert "YYYY-MM" in err


def test_the_spreadsheets_join_the_close_when_asked(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"

    status, _, err = close_month(site, facility_id, "2026-12", target)
    assert status == 0, err
    assert not (target / "aging.csv").exists(), "pages alone unless the sheets are asked for"

    status, out, err = cli(
        site,
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        "2026-12",
        "--out",
        str(target),
        "--export",
    )
    assert status == 0, err
    assert "8 files" in out
    for name in ("aging.csv", "held.csv", "billed.csv"):
        assert (target / name).exists(), name


def test_the_sheets_are_the_ones_the_commands_write(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"
    status, _, err = cli(
        site,
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        "2026-12",
        "--out",
        str(target),
        "--export",
    )
    assert status == 0, err

    standalone = tmp_path / "aging.csv"
    status, _, err = cli(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2026-12-31T23:59:59.999999",
        "--export",
        str(standalone),
    )
    assert status == 0, err
    assert (target / "aging.csv").read_text(encoding="utf-8") == standalone.read_text(
        encoding="utf-8"
    )


def test_the_close_says_what_the_month_billed(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "close"

    status, _, err = close_month(site, facility_id, "2026-12", target)
    assert status == 0, err
    cover = (target / "cover.txt").read_text(encoding="utf-8")
    assert "billed.txt" in cover
    billed = (target / "billed.txt").read_text(encoding="utf-8")
    assert "BILLED, MONTH BY MONTH" in billed
    assert "$50.00" in billed


def test_every_site_closes_into_its_own_folder(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)
    add_facility(site, code="SOUTH")
    target = tmp_path / "group"

    status, out, err = cli(
        site, "report", "close", "--all-sites", "--month", "2026-12", "--out", str(target)
    )
    assert status == 0, err
    assert sorted(path.name for path in target.iterdir()) == ["NORTH", "SOUTH", "cover.txt"]
    assert (target / "NORTH" / "cover.txt").exists()
    assert (target / "SOUTH" / "cover.txt").exists()
    assert "2 site(s)" in out


def test_the_group_cover_totals_what_the_sites_say(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)
    add_facility(site, code="SOUTH")
    target = tmp_path / "group"

    status, out, err = cli(
        site, "--json", "report", "close", "--all-sites", "--month", "2026-12", "--out", str(target)
    )
    assert status == 0, err
    payload = json.loads(out)
    assert [row["code"] for row in payload["sites"]] == ["NORTH", "SOUTH"]
    cover = (target / "cover.txt").read_text(encoding="utf-8")
    assert "MONTH CLOSE, EVERY SITE" in cover
    assert "NORTH" in cover and "SOUTH" in cover
    total = sum(row["outstanding_cents"] for row in payload["sites"])
    assert f"${total // 100}.{total % 100:02d}" in cover


def test_the_close_needs_a_site_or_all_of_them(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site, "report", "close", "--month", "2026-12", "--out", str(tmp_path / "x")
    )
    assert status != 0
    assert "facility" in err.lower()


def test_the_cover_names_what_is_promised_after_the_close(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "50.00",
        "--for",
        "2027-01-15",
    )
    assert status == 0, err
    target = tmp_path / "close"

    status, out, err = cli(
        site,
        "--json",
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        "2026-12",
        "--out",
        str(target),
    )

    assert status == 0, err
    assert json.loads(out)["promised_cents"] == 5000
    cover = (target / "cover.txt").read_text()
    assert "Promised for after the close" in cover
    assert "$50.00" in cover
