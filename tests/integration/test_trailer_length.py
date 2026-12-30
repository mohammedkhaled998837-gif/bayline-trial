"""The door's trailer limit is checked when a booking names a trailer's length.

A door carries the longest trailer it takes. The limit was stored and shown and nothing read
it, so a booking for a 60 ft trailer on a 48 ft door was accepted and the yard found out at the
gate. A booking that names a length is refused when it does not fit; one that leaves the length
out says the limit was not checked rather than pretending the trailer fits.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_door, cli, site_ids


def _site(site: Path, *, limit_ft: int) -> tuple[str, str, str]:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id, code="D1")
    # The default door is 53 ft; set the limit the test wants through a second door.
    if limit_ft != 53:
        status, out, err = cli(
            site,
            "--json",
            "door",
            "add",
            "--facility",
            facility_id,
            "--code",
            "D2",
            "--kind",
            "dock",
            "--trailer-limit-ft",
            str(limit_ft),
        )
        assert status == 0, err
        door_id = json.loads(out)["id"]
    return facility_id, carrier_id, str(door_id)


def _book(
    site: Path, facility_id: str, carrier_id: str, door_id: str, length: str | None
) -> tuple[int, str, str]:
    """Book the standard window, naming the trailer's length when the test gives one."""

    arguments = [
        "--json",
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--door",
        door_id,
        "--kind",
        "live",
        "--start",
        "2026-03-02T10:00:00",
        "--end",
        "2026-03-02T11:00:00",
        "--allow-past",
    ]
    if length is not None:
        arguments += ["--trailer-length-ft", length]
    return cli(site, *arguments)


def test_a_trailer_longer_than_the_door_is_refused(site: Path) -> None:
    facility_id, carrier_id, door_id = _site(site, limit_ft=48)

    status, out, err = _book(site, facility_id, carrier_id, door_id, "60")

    assert status != 0
    said = out + err
    assert "48 ft" in said
    assert "60 ft" in said


def test_a_trailer_that_fits_is_booked(site: Path) -> None:
    facility_id, carrier_id, door_id = _site(site, limit_ft=53)

    status, out, err = _book(site, facility_id, carrier_id, door_id, "53")

    assert status == 0, err
    assert json.loads(out)["id"]


def test_a_booking_without_a_length_is_still_taken(site: Path) -> None:
    """The length is optional: a desk that does not know it yet is not blocked."""

    facility_id, carrier_id, door_id = _site(site, limit_ft=48)

    status, _out, err = _book(site, facility_id, carrier_id, door_id, None)

    assert status == 0, err


def test_a_length_that_is_not_a_trailer_is_refused(site: Path) -> None:
    facility_id, carrier_id, door_id = _site(site, limit_ft=53)

    status, out, err = _book(site, facility_id, carrier_id, door_id, "5")

    assert status != 0
    assert "trailer_length_ft" in out + err
