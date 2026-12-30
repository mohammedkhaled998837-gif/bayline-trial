"""A site cannot be shut for a day that still has trailers booked on it.

Closing over a live booking leaves a carrier with a window nobody will keep and a truck
at a locked gate. The day is refused with the bookings named, so the office moves them
first; once they are gone the day closes.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli


def site_ready(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and a door, with the site open every weekday."""

    facility_id = add_facility(site)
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


def close_day(site: Path, facility_id: str, day: str) -> tuple[int, str, str]:
    """Shut the site for one day."""

    return cli(
        site,
        "facility",
        "closure",
        "add",
        "--facility",
        facility_id,
        "--date",
        day,
        "--reason",
        "stock take",
    )


def test_a_day_with_a_booking_on_it_is_not_closed(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    status, _, err = book(site, facility_id, carrier_id, dock, "2027-07-06")
    assert status == 0, err

    status, _, err = close_day(site, facility_id, "2027-07-06")

    assert status == 1
    assert "has 1 live booking(s) on 2027-07-06" in err
    assert "move or cancel them before closing the day" in err


def test_the_day_closes_once_the_booking_is_cancelled(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    book(site, facility_id, carrier_id, dock, "2027-07-06")
    _, out, _ = cli(
        site,
        "--json",
        "appointment",
        "list",
        "--facility",
        facility_id,
        "--start",
        "2027-07-01T00:00:00",
        "--end",
        "2027-07-31T00:00:00",
    )
    appointment_id = out.split('"id": "')[1].split('"')[0]
    status, _, err = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "cancelled"
    )
    assert status == 0, err

    status, _, err = close_day(site, facility_id, "2027-07-06")

    assert status == 0, err


def test_a_day_nobody_booked_closes_straight_away(site: Path) -> None:
    facility_id, _carrier_id, _dock = site_ready(site)

    status, _, err = close_day(site, facility_id, "2027-07-07")

    assert status == 0, err
