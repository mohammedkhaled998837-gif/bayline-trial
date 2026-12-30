"""Bookings that no longer fit the site's own calendar.

A booking is checked against opening hours and closed days when it is made. Hours and
closed days change afterwards, and a truck that arrives to a shut gate is the cost of
never asking again. This report asks again, over a window.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli

WINDOW = ("--start", "2027-09-01T00:00:00", "--end", "2027-10-01T00:00:00")


def site_ready(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and a dock."""

    facility_id = add_facility(site, zone="UTC")
    carrier_id = add_carrier(site, code="ACME")
    return facility_id, carrier_id, add_door(site, facility_id, code="DOCK-1")


def book(site: Path, facility_id: str, carrier_id: str, door_id: str, day: str):
    """Book one hour on the dock on one day."""

    return cli(
        site,
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--kind",
        "live",
        "--start",
        f"{day}T09:00:00",
        "--end",
        f"{day}T10:00:00",
        "--door",
        door_id,
        "--allow-past",
    )


def off_hours(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The off-hours report as JSON."""

    status, out, err = cli(
        site, "--json", "report", "off-hours", "--facility", facility_id, *WINDOW
    )
    assert status == 0, err
    return json.loads(out)


def set_hours(site: Path, facility_id: str, window: str) -> None:
    """Replace the site's opening hours with one window."""

    status, _, err = cli(site, "facility", "hours", "set", "--id", facility_id, "--window", window)
    assert status == 0, err


def test_a_booking_left_outside_new_hours_is_listed(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    set_hours(site, facility_id, "Tuesday=06:00-12:00")
    status, _, err = book(site, facility_id, carrier_id, dock, "2027-09-14")
    assert status == 0, err
    set_hours(site, facility_id, "Tuesday=13:00-17:00")

    (row,) = off_hours(site, facility_id)

    assert row["carrier_code"] == "ACME"
    assert row["door_code"] == "DOCK-1"
    assert row["reason"] == "outside the site's hours"


def test_a_booking_inside_the_site_hours_is_left_off(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    set_hours(site, facility_id, "Wednesday=06:00-12:00")
    book(site, facility_id, carrier_id, dock, "2027-09-15")

    assert off_hours(site, facility_id) == []


def test_a_cancelled_booking_is_left_off(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    set_hours(site, facility_id, "Thursday=06:00-12:00")
    book(site, facility_id, carrier_id, dock, "2027-09-16")
    set_hours(site, facility_id, "Thursday=13:00-17:00")
    _, out, _ = cli(
        site,
        "--json",
        "appointment",
        "list",
        "--facility",
        facility_id,
        *WINDOW,
    )
    appointment_id = out.split('"id": "')[1].split('"')[0]
    status, _, err = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "cancelled"
    )
    assert status == 0, err

    assert off_hours(site, facility_id) == []


def test_the_report_can_be_written_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    set_hours(site, facility_id, "Tuesday=06:00-12:00")
    book(site, facility_id, carrier_id, dock, "2027-09-14")
    set_hours(site, facility_id, "Tuesday=13:00-17:00")
    target = tmp_path / "off-hours.csv"

    status, _, err = cli(
        site,
        "report",
        "off-hours",
        "--facility",
        facility_id,
        *WINDOW,
        "--export",
        str(target),
    )

    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert text.splitlines()[0] == (
        "appointment_id,carrier_code,door_code,window_start,window_end,reason"
    )
    assert "ACME,DOCK-1" in text
    assert "outside the site's hours" in text
