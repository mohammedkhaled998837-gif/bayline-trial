"""The door reports as files: utilization per door and the load profile per hour.

A site takes the utilization table to a staffing meeting and the peak profile to whoever
sets the hours, and both end up in a spreadsheet. These run `report utilization --export`
and `report peak --export` over the same Monday the table is printed for, and check the
file carries the numbers the table and the JSON show.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli

MONDAY = ("--start", "2026-03-02T00:00:00", "--end", "2026-03-03T00:00:00")
WEEK = ("--start", "2026-03-01T22:00:00", "--end", "2026-03-08T22:00:00")


def build_monday(site: Path) -> str:
    """One door, open 06:00-08:00 on Mondays, with a booking in the first hour."""

    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.set_hours(site, facility_id, "Monday=06:00-08:00")
    status, _, err = bayline_cli.book_at(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        start="2026-03-02T04:00:00",
        end="2026-03-02T05:00:00",
    )
    assert status == 0, err
    return facility_id


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def utilization(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the utilization report for the Monday under test."""

    return bayline_cli.cli(
        site, "report", "utilization", "--facility", facility_id, *MONDAY, *arguments
    )


def peak(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the peak report for the Monday under test."""

    return bayline_cli.cli(site, "report", "peak", "--facility", facility_id, *MONDAY, *arguments)


def test_the_utilization_report_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id = build_monday(site)
    target = tmp_path / "utilization.csv"

    status, out, err = utilization(site, facility_id, "--export", str(target))

    assert status == 0, err
    assert "wrote utilization" in out
    (row,) = rows_of(target)
    assert row["door_code"] == "DOCK-1"
    assert row["appointments"] == "1"
    assert row["booked_minutes"] == "60"
    assert row["available_minutes"] == "1440"
    assert row["use_percent"] == "4.17"


def test_the_file_agrees_with_the_utilization_table(site: Path, tmp_path: Path) -> None:
    facility_id = build_monday(site)
    target = tmp_path / "utilization.csv"

    status, _, err = utilization(site, facility_id, "--export", str(target))
    assert status == 0, err
    status, out, err = bayline_cli.cli(
        site, "--json", "report", "utilization", "--facility", facility_id, *MONDAY
    )
    assert status == 0, err
    (payload,) = json.loads(out)
    (row,) = rows_of(target)
    assert int(row["booked_minutes"]) == payload["booked_minutes"]
    assert int(row["available_minutes"]) == payload["available_minutes"]


def test_the_peak_profile_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id = build_monday(site)
    target = tmp_path / "peak.csv"

    status, _, err = peak(site, facility_id, "--export", str(target))

    assert status == 0, err
    rows = rows_of(target)
    assert [row["hour"] for row in rows] == ["6", "7"]
    assert rows[0]["open_minutes"] == "60"
    assert rows[0]["booked_minutes"] == "60"
    assert rows[0]["use_percent"] == "100"
    assert rows[1]["booked_minutes"] == "0"


def test_the_weekday_profile_keeps_the_day_it_belongs_to(site: Path, tmp_path: Path) -> None:
    facility_id = build_monday(site)
    target = tmp_path / "weekdays.csv"

    status, _, err = bayline_cli.cli(
        site,
        "report",
        "peak",
        "--facility",
        facility_id,
        *WEEK,
        "--by-weekday",
        "--export",
        str(target),
    )

    assert status == 0, err
    rows = rows_of(target)
    assert {row["day"] for row in rows} == {"Monday"}
    assert {row["weekday"] for row in rows} == {"1"}
    assert [row["hour"] for row in rows] == ["6", "7"]
    assert rows[0]["use_percent"] == "100"


def test_a_shut_day_writes_only_the_header(site: Path, tmp_path: Path) -> None:
    facility_id = build_monday(site)
    target = tmp_path / "peak.csv"

    status, _, err = bayline_cli.cli(
        site,
        "report",
        "peak",
        "--facility",
        facility_id,
        "--start",
        "2026-03-03T00:00:00",
        "--end",
        "2026-03-04T00:00:00",
        "--export",
        str(target),
    )

    assert status == 0, err
    assert rows_of(target) == []
    assert target.read_text(encoding="utf-8").strip() == (
        "hour,open_minutes,booked_minutes,use_percent"
    )


def test_a_door_nobody_booked_still_reaches_the_file(site: Path, tmp_path: Path) -> None:
    facility_id = build_monday(site)
    bayline_cli.add_door(site, facility_id, code="DOCK-2")
    target = tmp_path / "utilization.csv"

    status, _, err = utilization(site, facility_id, "--export", str(target))

    assert status == 0, err
    rows = rows_of(target)
    assert [row["door_code"] for row in rows] == ["DOCK-1", "DOCK-2"]
    idle = rows[1]
    assert idle["appointments"] == "0"
    assert idle["booked_minutes"] == "0"
    assert idle["use_percent"] == "0.00"
