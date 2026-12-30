"""New opening hours cannot strand a booking that is already in.

A booking is checked against the hours when it is made. Changing the hours afterwards
turns a good booking into a truck at a shut gate, so the change is refused while a live
booking would fall outside the new hours, and goes through once they are moved.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli


def site_ready(site: Path) -> tuple[str, str, str]:
    """A facility open all day, a carrier and a dock."""

    facility_id = add_facility(site, zone="UTC")
    carrier_id = add_carrier(site, code="ACME")
    return facility_id, carrier_id, add_door(site, facility_id, code="DOCK-1")


def set_hours(site: Path, facility_id: str, window: str) -> tuple[int, str, str]:
    """Replace the site's opening hours with one window."""

    return cli(site, "facility", "hours", "set", "--id", facility_id, "--window", window)


def test_hours_that_leave_a_booking_outside_are_refused(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    status, _, err = cli(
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
        "2027-03-02T09:00:00",
        "--end",
        "2027-03-02T10:00:00",
        "--door",
        dock,
        "--allow-past",
    )
    assert status == 0, err

    status, _, err = set_hours(site, facility_id, "Tuesday=13:00-17:00")

    assert status == 1
    assert "has 1 live booking(s) outside the new hours" in err
    assert "move them before changing the hours" in err


def test_hours_that_keep_every_booking_inside_go_through(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    cli(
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
        "2027-03-02T09:00:00",
        "--end",
        "2027-03-02T10:00:00",
        "--door",
        dock,
        "--allow-past",
    )

    status, _, err = set_hours(site, facility_id, "Tuesday=06:00-12:00")

    assert status == 0, err


def test_a_site_with_nothing_booked_takes_any_hours(site: Path) -> None:
    facility_id, _carrier_id, _dock = site_ready(site)

    status, _, err = set_hours(site, facility_id, "Friday=08:00-12:00")

    assert status == 0, err
