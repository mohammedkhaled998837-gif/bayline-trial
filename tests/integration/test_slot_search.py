"""`appointment next`: the shortlist a dispatcher offers a carrier.

A single-day slot search answers "what fits on Thursday". The question that
actually reaches the desk is "when can I take this trailer", and the answer has
to walk forward until it finds windows, name the day each one falls on, and stop
as soon as it has enough. These tests run the real command against a real site.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli

DAY = "2026-03-02"
BOOKED_START = "2026-03-02T10:00:00Z"


def search(
    site: Path, facility_id: str, *extra: str, day: str = DAY, as_json: bool = True
) -> tuple[int, str, str]:
    """Run the next-window search with the arguments every case shares."""

    return bayline_cli.cli(
        site,
        *(["--json"] if as_json else []),
        "appointment",
        "next",
        "--facility",
        facility_id,
        "--from",
        day,
        "--duration",
        "60",
        "--as-of",
        f"{day}T00:00:00",
        *extra,
    )


def set_hours(site: Path, facility_id: str, *windows: str) -> None:
    """Replace the facility's opening hours with the windows given."""

    arguments = ["facility", "hours", "set", "--id", facility_id]
    for window in windows:
        arguments += ["--window", window]
    status, _, err = bayline_cli.cli(site, *arguments)
    assert status == 0, err


def test_the_shortlist_names_the_day_and_the_doors(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.book(site, facility_id, carrier_id, door_id=door_id)

    status, out, err = search(site, facility_id, "--count", "3")

    assert status == 0, err
    windows = json.loads(out)
    assert len(windows) == 3
    assert [window["date"] for window in windows] == [DAY] * 3
    assert all(window["free_doors"] == [door_id] for window in windows)
    starts = [window["start"] for window in windows]
    assert starts == sorted(starts)
    assert BOOKED_START not in starts


def test_the_search_walks_forward_to_the_next_day_that_has_room(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.book(site, facility_id, carrier_id, door_id=door_id)
    set_hours(site, facility_id, "Monday=06:00-08:00", "Tuesday=06:00-08:00")

    status, out, err = search(site, facility_id, "--count", "5", "--within-days", "3")

    assert status == 0, err
    windows = json.loads(out)
    assert {window["date"] for window in windows} == {DAY, "2026-03-03"}
    first_tuesday = next(window for window in windows if window["date"] == "2026-03-03")
    # The site keeps Cairo time, so a 06:00 opening is 04:00 UTC in March.
    assert first_tuesday["start"] == "2026-03-03T04:00:00Z"


def test_a_search_that_finds_nothing_says_so_and_exits_clean(site: Path) -> None:
    facility_id = bayline_cli.add_facility(site)
    bayline_cli.add_door(site, facility_id)
    set_hours(site, facility_id, "Monday=06:00-08:00")

    status, out, err = search(
        site, facility_id, "--within-days", "1", day="2026-03-03", as_json=False
    )

    assert status == 0, err
    assert out.strip() == "no window fits that visit within 1 day"


def test_a_search_wider_than_the_cap_is_refused(site: Path) -> None:
    facility_id = bayline_cli.add_facility(site)
    bayline_cli.add_door(site, facility_id)

    for flag, value in (("--within-days", "61"), ("--count", "51")):
        status, out, _ = search(site, facility_id, flag, value)
        assert status == 2
        assert json.loads(out)["code"] == "E_VALIDATION"


def test_the_shortlist_reads_as_a_table_when_asked(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.book(site, facility_id, carrier_id, door_id=door_id)

    status, out, err = search(site, facility_id, as_json=False)

    assert status == 0, err
    header, first = out.splitlines()[0], out.splitlines()[2]
    assert header.split() == ["DAY", "START", "END", "DOORS", "FREE", "ON"]
    assert first.startswith(DAY)
    assert door_id in first
