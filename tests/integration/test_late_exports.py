"""The late report as a file, per carrier and by the month the bills fell due.

A site chasing money sends the late list to a bookkeeper who works in a spreadsheet. These run
`report late --export` over both cuts and check the file says what the table says, including the
charge the report works out at the rate it was given.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def late(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the late report at a rate that makes the charge visible."""

    return cli(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--rate-bps",
        "1200",
        *arguments,
    )


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def test_the_late_report_comes_out_per_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "late.csv"

    status, _, err = late(site, facility_id, "--export", str(target))
    assert status == 0, err
    (row,) = rows_of(target)
    assert row["carrier_id"] == carrier_id
    assert int(row["late_invoices"]) == 1
    assert int(row["outstanding_cents"]) == 5000
    assert int(row["charge_cents"]) > 0


def test_the_file_agrees_with_the_table(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "late.csv"

    status, _, err = late(site, facility_id, "--export", str(target))
    assert status == 0, err
    _, out, _ = cli(
        site,
        "--json",
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--rate-bps",
        "1200",
    )
    (payload,) = json.loads(out)
    (row,) = rows_of(target)
    assert int(row["outstanding_cents"]) == payload["outstanding_cents"]
    assert int(row["charge_cents"]) == payload["charge_cents"]


def test_the_month_cut_keeps_the_month_and_the_charge(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "months.csv"

    status, _, err = late(site, facility_id, "--by-month", "--export", str(target))
    assert status == 0, err
    (row,) = rows_of(target)
    assert row["month_start"] == "2027-01-01"
    assert int(row["invoices"]) == 1
    assert int(row["outstanding_cents"]) == 5000
    assert int(row["charge_cents"]) > 0


def test_a_site_with_nothing_late_writes_a_header(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "late.csv"

    status, _, err = cli(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        "2026-12-01T00:00:00",
        "--export",
        str(target),
    )
    assert status == 0, err
    assert rows_of(target) == []
