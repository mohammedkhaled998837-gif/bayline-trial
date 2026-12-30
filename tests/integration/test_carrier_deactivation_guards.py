"""A carrier with a truck still booked in cannot be turned off.

Deactivating an account under a live window leaves a booking standing that nobody can
bill or answer, and the trailer still turns up at the gate. The desk is told how many
windows are open and when the first one starts, so it can move or cancel them first.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli


def site_with_a_carrier(site: Path) -> tuple[str, str, str]:
    """A facility, a carrier and a dock to book it into."""

    # A site on UTC, so the windows below read the way they are written: this file is
    # about a refusal, not about a clock.
    facility_id = add_facility(site, zone="UTC")
    carrier_id = add_carrier(site, code="ACME")
    return facility_id, carrier_id, add_door(site, facility_id, code="DOCK-1")


def book(site: Path, facility_id: str, carrier_id: str, door_id: str) -> tuple[int, str, str]:
    """Book one window in the future, so it is still live when the account is closed."""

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
        "2027-05-04T08:00:00",
        "--end",
        "2027-05-04T09:00:00",
        "--door",
        door_id,
        "--allow-past",
    )


def deactivate(site: Path, carrier_id: str) -> tuple[int, str, str]:
    """Close the carrier's account."""

    return cli(site, "carrier", "deactivate", "--id", carrier_id)


def test_a_carrier_still_booked_in_is_not_deactivated(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_carrier(site)
    status, _, err = book(site, facility_id, carrier_id, dock)
    assert status == 0, err

    status, _, err = deactivate(site, carrier_id)

    assert status == 1
    assert "still has 1 live booking(s)" in err
    assert "2027-05-04T08:00:00" in err
    assert "move or cancel them before deactivating" in err


def test_the_refused_carrier_stays_active(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_carrier(site)
    book(site, facility_id, carrier_id, dock)

    deactivate(site, carrier_id)

    _, out, _ = cli(site, "--json", "carrier", "list")
    assert '"status": "active"' in out


def test_the_carrier_can_be_deactivated_once_the_booking_is_cancelled(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_carrier(site)
    book(site, facility_id, carrier_id, dock)
    _, out, _ = cli(
        site,
        "--json",
        "appointment",
        "list",
        "--facility",
        facility_id,
        "--start",
        "2027-05-01T00:00:00",
        "--end",
        "2027-05-31T00:00:00",
    )
    appointment_id = out.split('"id": "')[1].split('"')[0]
    status, _, err = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "cancelled"
    )
    assert status == 0, err

    status, _, err = deactivate(site, carrier_id)

    assert status == 0, err


def test_a_carrier_with_nothing_booked_is_deactivated_straight_away(site: Path) -> None:
    _facility_id, carrier_id, _dock = site_with_a_carrier(site)

    status, _, err = deactivate(site, carrier_id)

    assert status == 0, err


def test_a_booking_already_completed_does_not_block_the_account(site: Path) -> None:
    facility_id, carrier_id, dock = site_with_a_carrier(site)
    book(site, facility_id, carrier_id, dock)
    _, out, _ = cli(
        site,
        "--json",
        "appointment",
        "list",
        "--facility",
        facility_id,
        "--start",
        "2027-05-01T00:00:00",
        "--end",
        "2027-05-31T00:00:00",
    )
    appointment_id = out.split('"id": "')[1].split('"')[0]
    for step in ("confirmed", "checked_in", "at_door", "completed"):
        status, _, err = cli(
            site, "appointment", "advance", "--id", appointment_id, "--status", step
        )
        assert status == 0, (step, err)

    status, _, err = deactivate(site, carrier_id)

    assert status == 0, err
