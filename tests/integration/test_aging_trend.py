"""The age bands at each month end: is the money getting older?

A single-day aging report cannot answer the question a site actually asks in a collections
meeting - is this the same money as last month, or is it older money? These run
`report aging --by-month` and check the trend is made of the same buckets the single-day report
prints, that the months run oldest first, and that the file carries the bands side by side.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli


def trend(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the aging trend for one facility."""

    return cli(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--by-month",
        *arguments,
    )


def test_the_trend_runs_from_the_oldest_month_end_to_the_newest(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--by-month",
        "--months",
        "3",
    )
    assert status == 0, err
    rows = json.loads(out)
    assert [row["month_end"] for row in rows] == ["2026-11-30", "2026-12-31", "2027-01-31"]
    assert all(len(row["bands_cents"]) == 4 for row in rows)
    assert rows[-1]["total_cents"] == sum(rows[-1]["bands_cents"])


def test_the_bands_are_the_ones_the_single_day_report_prints(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    _, out, _ = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--by-month",
        "--months",
        "2",
    )
    january = json.loads(out)[-1]
    _, single, _ = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
    )
    buckets = json.loads(single)
    assert january["bands_cents"] == [bucket["total_cents"] for bucket in buckets]
    assert january["oldest_cents"] == buckets[-1]["total_cents"]


def test_the_page_says_what_the_last_close_left_oldest(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "trend.txt"

    status, _, err = trend(site, facility_id, "--out", str(target))
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "AGING, MONTH BY MONTH" in text
    assert "North Yard (NORTH)" in text
    assert "Oldest band at the last close" in text


def test_the_file_keeps_the_bands_in_their_own_columns(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "trend.csv"

    status, _, err = trend(site, facility_id, "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert len(rows) == 6, "the default window is six month ends"
    assert set(rows[0]) == {
        "month_end",
        "band_0_30_cents",
        "band_31_60_cents",
        "band_61_90_cents",
        "band_90_plus_cents",
        "total_cents",
    }
    for row in rows:
        assert int(row["total_cents"]) == sum(
            int(row[key]) for key in row if key.startswith("band_")
        )


def test_the_table_carries_the_same_figures(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = trend(site, facility_id, "--months", "2")
    assert status == 0, err
    assert "MONTH END" in out
    assert "90+" in out
    assert "2027-01-31" in out


def test_both_cuts_at_once_are_refused(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = trend(site, facility_id, "--by-carrier")
    assert status != 0
    assert "--by-carrier or --by-month" in err


def test_the_trend_honours_the_carrier_filter(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    other = add_carrier(site, code="OTHER")

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--by-month",
        "--carrier",
        carrier_id,
    )
    assert status == 0, err
    mine = json.loads(out)
    assert mine[-1]["total_cents"] == 5000

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-31T00:00:00",
        "--by-month",
        "--carrier",
        other,
    )
    assert status == 0, err
    theirs = json.loads(out)
    assert theirs[-1]["total_cents"] == 0
