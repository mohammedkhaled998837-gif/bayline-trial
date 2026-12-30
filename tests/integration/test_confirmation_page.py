"""The confirmation a carrier is sent when a window is agreed.

It is the page a dispatcher forwards, so it has to name the site, the carrier,
the window on the site's clock, the door and what the trailer is carrying, and
it has to be a file only the operator can read when it is written to disk.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration import cli_support as bayline_cli


def booked(site: Path) -> str:
    """A confirmed booking with a door, and its identifier."""

    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    # Booked on UTC, so the page has to do the work of moving it to the site's clock.
    return bayline_cli.book_and_advance(site, facility_id, carrier_id, door_id=door_id, zone="UTC")


def test_the_confirmation_names_the_window_on_the_site_clock(site: Path) -> None:
    appointment_id = booked(site)

    status, page, err = bayline_cli.cli(site, "appointment", "document", "--id", appointment_id)

    assert status == 0, err
    assert "APPOINTMENT CONFIRMATION  CONFIRMED" in page
    assert "North Yard (NORTH)" in page
    assert "ACME (ACME)" in page
    assert "12:00-13:00" in page
    assert "2026-03-02" in page
    assert "DOCK-1" in page
    assert "Please arrive within the booked window" in page


def test_the_confirmation_can_be_written_to_a_private_file(site: Path, tmp_path: Path) -> None:
    appointment_id = booked(site)
    target = tmp_path / "confirmation.txt"

    status, out, err = bayline_cli.cli(
        site, "appointment", "document", "--id", appointment_id, "--out", str(target)
    )

    assert status == 0, err
    assert str(target) in out
    assert target.stat().st_mode & 0o777 == 0o600
    assert "APPOINTMENT CONFIRMATION" in target.read_text(encoding="utf-8")
