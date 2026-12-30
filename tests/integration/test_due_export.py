"""The due list as a file the payment run is worked from.

`export due` writes the list for a window, but `report due` - the command the office actually
runs before a payment run - printed a table and a page and wrote no file. These run it with
`--export` and check the file says what the table says.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def due(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the due list over a window that holds the bill."""

    return cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        "2026-12-01T00:00:00",
        "--within",
        "90",
        *arguments,
    )


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def test_the_due_list_comes_out_as_rows(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "due.csv"

    status, _, err = due(site, facility_id, "--export", str(target))
    assert status == 0, err
    (row,) = rows_of(target)
    assert row["number"].startswith("NORTH-2026-")
    assert int(row["outstanding_cents"]) == 5000
    assert int(row["days_until"]) > 0


def test_the_file_is_the_one_export_due_writes(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    report_file = tmp_path / "report.csv"
    export_file = tmp_path / "export.csv"

    status, _, err = due(site, facility_id, "--export", str(report_file))
    assert status == 0, err
    status, _, err = cli(
        site,
        "export",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        "2026-12-01T00:00:00",
        "--within",
        "90",
        "--out",
        str(export_file),
    )
    assert status == 0, err
    assert report_file.read_text(encoding="utf-8") == export_file.read_text(encoding="utf-8")


def test_the_file_agrees_with_the_json(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "due.csv"

    status, _, err = due(site, facility_id, "--export", str(target))
    assert status == 0, err
    _, out, _ = cli(
        site,
        "--json",
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        "2026-12-01T00:00:00",
        "--within",
        "90",
    )
    (payload,) = json.loads(out)
    (row,) = rows_of(target)
    assert row["invoice_id"] == payload["invoice_id"]
    assert int(row["outstanding_cents"]) == payload["outstanding_cents"]


def test_an_empty_window_writes_a_header(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "due.csv"

    status, _, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        "2026-12-01T00:00:00",
        "--within",
        "1",
        "--export",
        str(target),
    )
    assert status == 0, err
    assert rows_of(target) == []


def test_the_rollup_comes_out_as_its_own_file(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "carriers.csv"

    status, _, err = due(site, facility_id, "--by-carrier", "--export", str(target))
    assert status == 0, err
    (row,) = rows_of(target)
    assert row["carrier_id"] == carrier_id
    assert int(row["invoices"]) == 1
    assert int(row["total_cents"]) == 5000
