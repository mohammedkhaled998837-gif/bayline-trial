"""A position cannot go into maintenance under a trailer that is still booked on it.

Taking a door out of service while a carrier holds a window on it leaves the truck at
the gate with nowhere to go, and the office only finds out when it arrives. The door is
refused with the bookings named instead, and it goes down cleanly once they are moved.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli


def site_with_a_dock(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and one dock door."""

    # A site on UTC, so the windows below read the way they are written: this file is
    # about a refusal, not about a clock.
    facility_id = add_facility(site, zone="UTC")
    carrier_id = add_carrier(site, code="ACME")
    return facility_id, carrier_id, add_door(site, facility_id, code="DOCK-1")


def book(
    site: Path, facility_id: str, carrier_id: str, door_id: str, start: str, end: str
) -> tuple[int, str, str]:
    """Book one live window on the dock."""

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
        start,
        "--end",
        end,
        "--door",
        door_id,
        "--allow-past",
    )


def close_door(site: Path, door_id: str) -> tuple[int, str, str]:
    """Take the door out of service."""

    return cli(site, "door", "close", "--id", door_id)


def door_status(site: Path, facility_id: str, door_id: str) -> str:
    """The door's status as the CLI reports it."""

    _, out, _ = cli(site, "--json", "door", "list", "--facility", facility_id)
    return next(door["status"] for door in json.loads(out) if door["id"] == door_id)


def test_a_dock_with_a_booking_still_on_it_is_not_taken_out_of_service(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_dock(site)
    status, _, err = book(
        site, facility_id, carrier_id, dock, "2027-04-02T08:00:00", "2027-04-02T09:00:00"
    )
    assert status == 0, err

    status, _, err = close_door(site, dock)

    assert status == 1
    assert "still has 1 live booking(s) on it" in err
    assert "2027-04-02T08:00:00" in err
    assert "reschedule them before taking it out of service" in err


def test_the_refused_door_stays_in_service(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_dock(site)
    book(site, facility_id, carrier_id, dock, "2027-04-02T08:00:00", "2027-04-02T09:00:00")

    close_door(site, dock)

    assert door_status(site, facility_id, dock) == "active"


def test_the_door_goes_down_once_the_booking_is_moved(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_dock(site)
    book(site, facility_id, carrier_id, dock, "2027-04-02T08:00:00", "2027-04-02T09:00:00")
    _, out, _ = cli(
        site,
        "--json",
        "appointment",
        "list",
        "--facility",
        facility_id,
        "--start",
        "2027-04-01T00:00:00",
        "--end",
        "2027-04-30T00:00:00",
    )
    appointment_id = json.loads(out)[0]["id"]
    status, _, err = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "cancelled"
    )
    assert status == 0, err

    status, _, err = close_door(site, dock)

    assert status == 0, err
    assert door_status(site, facility_id, dock) == "out_of_service"


def test_a_dock_nobody_booked_goes_down_straight_away(site: Path) -> None:
    facility_id, _carrier_id, dock = site_with_a_dock(site)

    status, _, err = close_door(site, dock)

    assert status == 0, err
    assert door_status(site, facility_id, dock) == "out_of_service"


def test_a_booking_cannot_be_added_to_a_door_already_in_maintenance(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_dock(site)
    close_door(site, dock)

    status, _, err = book(
        site, facility_id, carrier_id, dock, "2027-04-02T08:00:00", "2027-04-02T09:00:00"
    )

    assert status == 1
    assert "DOCK-1 is out of service" in err
