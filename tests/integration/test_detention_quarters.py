"""Detention billed quarter by quarter, for the review a site holds four times a year.

The month cut was the furthest the detention report looked. These run `report detention
--by-quarter` and check a quarter is exactly the sum of its months, that the cut comes as a
table, a page and a file, and that asking for two cuts at once is refused.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-01-01T00:00:00", "--end", "2027-07-01T00:00:00")


def quarter(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the quarterly detention cut."""

    return cli(
        site,
        "--json",
        "report",
        "detention",
        "--facility",
        facility_id,
        *WINDOW,
        "--by-quarter",
        *arguments,
    )


def test_a_quarter_is_the_sum_of_its_months(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = quarter(site, facility_id)
    assert status == 0, err
    (row,) = json.loads(out)
    assert row["quarter_start"] == "2026-01-01"

    _, months, _ = cli(
        site, "--json", "report", "detention", "--facility", facility_id, *WINDOW, "--by-month"
    )
    billed = sum(month["total_cents"] for month in json.loads(months))
    assert row["total_cents"] == billed
    assert row["lines"] == sum(month["lines"] for month in json.loads(months))


def test_the_page_names_the_quarter(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "quarters.txt"

    status, _, err = quarter(site, facility_id, "--out", str(target))
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "DETENTION BY QUARTER" in text
    assert "2026-01-01" in text


def test_the_file_carries_the_quarter_and_its_minutes(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "quarters.csv"

    status, _, err = quarter(site, facility_id, "--export", str(target))
    assert status == 0, err
    (row,) = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert row["quarter_start"] == "2026-01-01"
    assert int(row["billable_minutes"]) == 1440
    assert int(row["total_cents"]) == 5000


def test_two_cuts_at_once_are_refused(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        *WINDOW,
        "--by-quarter",
        "--by-month",
    )
    assert status != 0
    assert "not more than one" in err
