"""The doors nothing has been booked on for a month.

A site asks this before it closes a position or puts a second shift on it. The idle
report counts empty days for every door; this keeps the ones that took nothing at all
in the window.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli

AS_OF = "2027-08-31T00:00:00"


def site_with_two_doors(site: Path) -> tuple[str, str, str, str]:
    """A facility, a carrier, a used dock and a quiet one."""

    facility_id = add_facility(site)
    carrier_id = add_carrier(site, code="ACME")
    return (
        facility_id,
        carrier_id,
        add_door(site, facility_id, code="DOCK-1"),
        add_door(site, facility_id, code="DOCK-2"),
    )


def dormant(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The dormant report as JSON."""

    status, out, err = cli(
        site, "--json", "report", "dormant", "--facility", facility_id, "--as-of", AS_OF
    )
    assert status == 0, err
    return json.loads(out)


def test_a_door_with_no_booking_is_listed(site: Path) -> None:
    facility_id, _carrier_id, _used, _quiet = site_with_two_doors(site)

    codes = [row["door_code"] for row in dormant(site, facility_id)]

    assert codes == ["DOCK-1", "DOCK-2"]
    assert all(row["idle_days"] == row["days"] for row in dormant(site, facility_id))


def test_a_door_that_took_a_booking_is_left_off(site: Path) -> None:
    facility_id, carrier_id, dock, _quiet = site_with_two_doors(site)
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
        "2027-08-10T09:00:00",
        "--end",
        "2027-08-10T10:00:00",
        "--door",
        dock,
        "--allow-past",
    )
    assert status == 0, err

    rows = dormant(site, facility_id)

    assert [row["door_code"] for row in rows] == ["DOCK-2"]


def test_a_booking_older_than_the_window_does_not_count(site: Path) -> None:
    facility_id, carrier_id, dock, _quiet = site_with_two_doors(site)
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
        "2027-01-10T09:00:00",
        "--end",
        "2027-01-10T10:00:00",
        "--door",
        dock,
        "--allow-past",
    )

    rows = dormant(site, facility_id)

    assert "DOCK-1" in [row["door_code"] for row in rows]
