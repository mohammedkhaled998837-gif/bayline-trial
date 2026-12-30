"""The gate sheet: one day's bookings as the page the gate works from.

The sheet is what a gatehouse pins up, so it has to be ordered, complete on the
facts the gate acts on, quiet about bookings that are no longer coming, and loud
about a day the site is shut.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration import cli_support as bayline_cli


def booked_day(site: Path) -> str:
    """A facility with one booking on the day and one that was cancelled."""

    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    # Both booked on UTC, so the sheet has to move them to the site's clock: 10:00 and
    # 12:00 UTC are 12:00 and 14:00 at the yard.
    bayline_cli.book_and_advance(
        site, facility_id, carrier_id, "cancelled", door_id=door_id, zone="UTC"
    )
    bayline_cli.book_and_advance(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        start="2026-03-02T12:00:00",
        end="2026-03-02T13:00:00",
        zone="UTC",
    )
    return facility_id


def sheet(site: Path, facility_id: str, *extra: str) -> tuple[int, str, str]:
    return bayline_cli.cli(
        site, "appointment", "sheet", "--facility", facility_id, "--date", "2026-03-02", *extra
    )


def test_the_sheet_lists_the_day_in_order_and_leaves_out_cancellations(site: Path) -> None:
    facility_id = booked_day(site)

    status, page, err = sheet(site, facility_id)

    assert status == 0, err
    lines = page.splitlines()
    assert lines[1] == "GATE SHEET  Monday 2026-03-02"
    assert "North Yard (NORTH)" in page
    assert "TIME" in page and "REFERENCE" in page
    # Read on the site's clock, which is two hours ahead of the default zone.
    assert "10:00-11:00" not in page
    assert "12:00-13:00" not in page
    assert "14:00-15:00" in page
    assert "ACME" in page
    assert "1 booking(s) on 1 door(s)" in page


def test_a_closed_day_says_so_on_the_sheet(site: Path) -> None:
    facility_id, _ = bayline_cli.site_ids(site)
    bayline_cli.cli(
        site,
        "facility",
        "closure",
        "add",
        "--facility",
        facility_id,
        "--date",
        "2026-03-02",
        "--reason",
        "Eid",
    )

    status, page, err = sheet(site, facility_id)

    assert status == 0, err
    assert "SITE CLOSED: 2026-03-02 (Eid)" in page
    assert "nothing booked" in page


def test_the_sheet_can_be_written_to_a_file(site: Path, tmp_path: Path) -> None:
    facility_id = booked_day(site)
    target = tmp_path / "sheet.txt"

    status, out, err = sheet(site, facility_id, "--out", str(target))

    assert status == 0, err
    assert str(target) in out
    assert "GATE SHEET" in target.read_text(encoding="utf-8")
    assert target.stat().st_mode & 0o777 == 0o600
