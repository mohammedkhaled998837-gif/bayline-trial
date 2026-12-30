"""The scorecard as a file the operations meeting can sort.

The scorecard was a table and a page. These run `report scorecard --export` and check the file
carries the same outcomes the table prints, with the kept share as basis points so a spreadsheet
can sort on it instead of reading a formatted percentage.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2027-07-01T00:00:00")


def scorecard(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the scorecard for the window every test uses."""

    return cli(site, "report", "scorecard", "--facility", facility_id, *WINDOW, *arguments)


def test_the_scorecard_comes_out_as_rows(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "scorecard.csv"

    status, _, err = scorecard(site, facility_id, "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert rows, "the carriers that booked something are on the file"
    assert set(rows[0]) == {
        "carrier_id",
        "booked",
        "completed",
        "cancelled",
        "no_shows",
        "open_bookings",
        "arrivals",
        "late_arrivals",
        "lateness_minutes",
        "completion_basis_points",
    }


def test_the_file_agrees_with_the_json(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "scorecard.csv"

    status, _, err = scorecard(site, facility_id, "--export", str(target))
    assert status == 0, err
    _, out, _ = cli(site, "--json", "report", "scorecard", "--facility", facility_id, *WINDOW)
    payloads = json.loads(out)
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert len(rows) == len(payloads)
    for row, payload in zip(rows, payloads, strict=True):
        assert row["carrier_id"] == payload["carrier_id"]
        assert int(row["booked"]) == payload["booked"]
        assert int(row["completed"]) == payload["completed"]


def test_a_carrier_filter_narrows_the_file(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "mine.csv"

    status, _, err = scorecard(site, facility_id, "--carrier", carrier_id, "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert {row["carrier_id"] for row in rows} == {carrier_id}
