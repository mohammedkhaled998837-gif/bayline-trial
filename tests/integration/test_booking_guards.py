"""A dock cannot be promised twice, and a window has to be a window.

The booking rules are what stop two carriers turning up for one door, and what stop a
"live" visit being booked onto a yard space that has no dock. Every one of them refuses
today; these are the regressions that keep them refusing.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli


def site_with_doors(site: Path) -> tuple[str, str, str, str, str]:
    """One facility, two carriers, a dock and a yard space."""

    facility_id = add_facility(site)
    first = add_carrier(site, code="ACME")
    second = add_carrier(site, code="OTHER")
    dock = add_door(site, facility_id, code="DOCK-1")
    yard = add_door(site, facility_id, code="YARD-1", kind="yard")
    return facility_id, first, second, dock, yard


def book(
    site: Path,
    facility_id: str,
    carrier_id: str,
    *,
    door_id: str,
    start: str,
    end: str,
    kind: str = "live",
) -> tuple[int, str, str]:
    """Book one window at an exact time, past or not."""

    return cli(
        site,
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--kind",
        kind,
        "--start",
        start,
        "--end",
        end,
        "--door",
        door_id,
        "--allow-past",
    )


def test_two_carriers_cannot_hold_one_dock_at_once(site: Path) -> None:
    facility_id, first, second, dock, _yard = site_with_doors(site)
    status, _, err = book(
        site,
        facility_id,
        first,
        door_id=dock,
        start="2026-03-02T10:00:00",
        end="2026-03-02T11:00:00",
    )
    assert status == 0, err

    status, _, err = book(
        site,
        facility_id,
        second,
        door_id=dock,
        start="2026-03-02T10:30:00",
        end="2026-03-02T11:30:00",
    )

    assert status == 1
    assert err.strip() != ""


def test_the_same_dock_can_be_held_back_to_back(site: Path) -> None:
    facility_id, first, second, dock, _yard = site_with_doors(site)
    book(
        site,
        facility_id,
        first,
        door_id=dock,
        start="2026-03-02T10:00:00",
        end="2026-03-02T11:00:00",
    )

    status, _, err = book(
        site,
        facility_id,
        second,
        door_id=dock,
        start="2026-03-02T11:00:00",
        end="2026-03-02T12:00:00",
    )

    assert status == 0, err


def test_a_live_visit_cannot_be_booked_on_a_yard_space(site: Path) -> None:
    facility_id, first, _second, _dock, yard = site_with_doors(site)

    status, _, err = book(
        site,
        facility_id,
        first,
        door_id=yard,
        start="2026-03-02T10:00:00",
        end="2026-03-02T11:00:00",
    )

    assert status == 1
    assert err.strip() != ""


def test_a_window_shorter_than_the_minimum_is_refused(site: Path) -> None:
    facility_id, first, _second, dock, _yard = site_with_doors(site)

    status, _, err = book(
        site,
        facility_id,
        first,
        door_id=dock,
        start="2026-03-02T10:00:00",
        end="2026-03-02T10:10:00",
    )

    assert status == 2
    assert "minutes" in err


def test_a_window_longer_than_the_maximum_is_refused(site: Path) -> None:
    facility_id, first, _second, dock, _yard = site_with_doors(site)

    status, _, err = book(
        site,
        facility_id,
        first,
        door_id=dock,
        start="2026-03-02T06:00:00",
        end="2026-03-02T15:00:00",
    )

    assert status == 2
    assert "minutes" in err


def test_a_window_that_ends_before_it_starts_is_refused(site: Path) -> None:
    facility_id, first, _second, dock, _yard = site_with_doors(site)

    status, _, err = book(
        site,
        facility_id,
        first,
        door_id=dock,
        start="2026-03-02T11:00:00",
        end="2026-03-02T10:00:00",
    )

    assert status == 2
    assert err.strip() != ""
