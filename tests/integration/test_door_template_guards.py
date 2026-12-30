"""A door a standing weekly booking points at cannot go into maintenance.

The template keeps asking for that door every week, and with the door out of service every
one of those bookings is refused, so the carrier finds out week by week. The template is
retired or moved first, then the door goes down.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, add_template, cli


def site_ready(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and one dock."""

    facility_id = add_facility(site, zone="UTC")
    carrier_id = add_carrier(site, code="ACME")
    return facility_id, carrier_id, add_door(site, facility_id, code="DOCK-1")


def close_door(site: Path, door_id: str) -> tuple[int, str, str]:
    """Take the door out of service."""

    return cli(site, "door", "close", "--id", door_id)


def test_a_door_with_a_standing_booking_cannot_go_into_maintenance(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    status, _, err = add_template(site, facility_id, carrier_id, door_id=dock)
    assert status == 0, err

    status, _, err = close_door(site, dock)

    assert status == 1
    assert "standing booking(s)" in err
    assert "retire or move them before taking it out of service" in err


def test_the_door_goes_down_once_the_template_is_retired(site: Path) -> None:
    facility_id, carrier_id, dock = site_ready(site)
    add_template(site, facility_id, carrier_id, door_id=dock)
    _, out, _ = cli(site, "--json", "template", "list", "--facility", facility_id)
    template_id = out.split('"id": "')[1].split('"')[0]
    status, _, err = cli(site, "template", "retire", "--id", template_id)
    assert status == 0, err

    status, _, err = close_door(site, dock)

    assert status == 0, err


def test_a_door_with_no_standing_booking_still_closes(site: Path) -> None:
    _facility_id, _carrier_id, dock = site_ready(site)

    status, _, err = close_door(site, dock)

    assert status == 0, err
