"""`report peak`: the hour of the day a site runs out of doors.

A planner asking for another door is really asking which hour is full. This
command answers it from the site's own hours, its live doors and the bookings
that are still standing, in the site's clock rather than the operator's.
"""

from __future__ import annotations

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
    # Read in UTC by default: 04:00Z is the 06:00 the site opens on its clock.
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


def peak(site: Path, facility_id: str, *, as_json: bool = False) -> tuple[int, str, str]:
    """Run the peak report for the Monday under test."""

    return bayline_cli.cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "peak",
        "--facility",
        facility_id,
        *MONDAY,
    )


def test_the_busiest_hour_is_the_one_with_a_trailer_in_it(site: Path) -> None:
    facility_id = build_monday(site)

    status, out, err = peak(site, facility_id, as_json=True)

    assert status == 0, err
    hours = json.loads(out)
    assert [row["hour"] for row in hours] == [6, 7]
    assert hours[0] == {"hour": 6, "open_minutes": 60, "booked_minutes": 60, "use_percent": 100}
    assert hours[1]["booked_minutes"] == 0
    assert hours[1]["use_percent"] == 0


def test_the_table_names_the_hour_and_the_share(site: Path) -> None:
    facility_id = build_monday(site)

    status, out, err = peak(site, facility_id)

    assert status == 0, err
    assert out.splitlines()[0].split() == ["HOUR", "OPEN", "MIN", "BOOKED", "MIN", "USE"]
    assert "06:00" in out
    assert "100%" in out


def test_a_day_the_site_is_closed_reports_nothing(site: Path) -> None:
    facility_id = build_monday(site)

    status, out, err = bayline_cli.cli(
        site,
        "--json",
        "report",
        "peak",
        "--facility",
        facility_id,
        "--start",
        "2026-03-03T00:00:00",
        "--end",
        "2026-03-04T00:00:00",
    )

    assert status == 0, err
    assert json.loads(out) == []


def weekday_profile(site: Path, facility_id: str, *, as_json: bool = False) -> tuple[int, str, str]:
    """Run the weekday profile for the week under test."""

    return bayline_cli.cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "peak",
        "--facility",
        facility_id,
        *WEEK,
        "--by-weekday",
    )


def test_the_profile_can_be_split_by_weekday(site: Path) -> None:
    facility_id = build_monday(site)

    status, out, err = weekday_profile(site, facility_id, as_json=True)

    assert status == 0, err
    rows = json.loads(out)
    # One Monday of hours, and nothing for the days the site is shut.
    assert {row["day"] for row in rows} == {"Monday"}
    assert [row["hour"] for row in rows] == [6, 7]
    assert rows[0]["use_percent"] == 100


def test_the_weekday_profile_reads_as_a_table(site: Path) -> None:
    facility_id = build_monday(site)

    status, out, err = weekday_profile(site, facility_id)

    assert status == 0, err
    assert out.splitlines()[0].split() == ["DAY", "HOUR", "OPEN", "MIN", "BOOKED", "MIN", "USE"]
    assert "Monday" in out
