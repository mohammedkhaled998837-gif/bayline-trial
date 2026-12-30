"""A door's empty days are counted where the operator's calendar is.

Booked minutes answer "how full was the month"; they do not answer "which position sat
empty for a week". This report counts the calendar days in the site's own clock that
carried nothing, and the longest stretch in one go, so a door that took one booking in
ten days reads as nine days idle rather than as a busy month.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli

WINDOW = ("2027-06-01T00:00:00", "2027-06-11T00:00:00")


def site_with_doors(site: Path) -> tuple[str, str, str, str]:
    """A facility, a carrier and two doors."""

    facility_id = add_facility(site, zone="UTC")
    carrier_id = add_carrier(site, code="ACME")
    return (
        facility_id,
        carrier_id,
        add_door(site, facility_id, code="DOCK-1"),
        add_door(site, facility_id, code="DOCK-2"),
    )


def book(site: Path, facility_id: str, carrier_id: str, door_id: str, day: str):
    """Book one hour on a door on one day."""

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
        f"{day}T08:00:00",
        "--end",
        f"{day}T09:00:00",
        "--door",
        door_id,
        "--allow-past",
    )


def idle(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The idle report for the ten-day window, as JSON."""

    status, out, err = cli(
        site,
        "--json",
        "report",
        "idle",
        "--facility",
        facility_id,
        "--start",
        WINDOW[0],
        "--end",
        WINDOW[1],
    )
    assert status == 0, err
    return json.loads(out)


def test_a_door_with_nothing_booked_is_idle_every_day(site: Path) -> None:
    facility_id, _carrier_id, _dock, _yard = site_with_doors(site)

    rows = {row["door_code"]: row for row in idle(site, facility_id)}

    assert rows["DOCK-1"]["days"] == 10
    assert rows["DOCK-1"]["idle_days"] == 10
    assert rows["DOCK-1"]["longest_idle_run"] == 10


def test_a_booked_day_is_not_counted_as_idle(site: Path) -> None:
    facility_id, carrier_id, dock, _yard = site_with_doors(site)
    status, _, err = book(site, facility_id, carrier_id, dock, "2027-06-01")
    assert status == 0, err

    rows = {row["door_code"]: row for row in idle(site, facility_id)}

    assert rows["DOCK-1"]["idle_days"] == 9
    assert rows["DOCK-1"]["booked_minutes"] == 60


def test_the_longest_run_is_the_longest_stretch_between_bookings(site: Path) -> None:
    facility_id, carrier_id, dock, _yard = site_with_doors(site)
    book(site, facility_id, carrier_id, dock, "2027-06-04")
    book(site, facility_id, carrier_id, dock, "2027-06-09")

    rows = {row["door_code"]: row for row in idle(site, facility_id)}

    assert rows["DOCK-1"]["idle_days"] == 8
    assert rows["DOCK-1"]["longest_idle_run"] == 4


def test_a_cancelled_booking_does_not_fill_a_day(site: Path) -> None:
    facility_id, carrier_id, dock, _yard = site_with_doors(site)
    book(site, facility_id, carrier_id, dock, "2027-06-02")
    _, out, _ = cli(
        site,
        "--json",
        "appointment",
        "list",
        "--facility",
        facility_id,
        "--start",
        WINDOW[0],
        "--end",
        WINDOW[1],
    )
    appointment_id = json.loads(out)[0]["id"]
    status, _, err = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "cancelled"
    )
    assert status == 0, err

    rows = {row["door_code"]: row for row in idle(site, facility_id)}

    assert rows["DOCK-1"]["idle_days"] == 10
    assert rows["DOCK-1"]["booked_minutes"] == 0


def test_the_report_can_be_written_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _dock, _yard = site_with_doors(site)
    target = tmp_path / "idle.csv"

    status, _, err = cli(
        site,
        "report",
        "idle",
        "--facility",
        facility_id,
        "--start",
        WINDOW[0],
        "--end",
        WINDOW[1],
        "--export",
        str(target),
    )

    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "door_code,days,idle_days,longest_idle_run,booked_minutes"
    assert "DOCK-2,10,10,10,0" in text


def test_the_days_are_counted_in_the_site_clock(site: Path) -> None:
    """A window that ends at two in the morning Cairo time still touches that day."""

    facility_id = add_facility(site, code="CAIRO", zone="Africa/Cairo")
    add_door(site, facility_id, code="DOCK-1")

    status, out, err = cli(
        site,
        "--json",
        "--timezone",
        "UTC",
        "report",
        "idle",
        "--facility",
        facility_id,
        "--start",
        WINDOW[0],
        "--end",
        WINDOW[1],
    )

    assert status == 0, err
    assert json.loads(out)[0]["days"] == 11
