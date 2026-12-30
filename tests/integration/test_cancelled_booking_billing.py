"""A booking that was cancelled is never billed, however long the trailer sat.

A cancelled window is one the carrier gave back, so there is no stay to charge for. These
raise the case the way an operator would - cancel the booking, then draft the month - and
check the draft refuses rather than billing a visit that never happened.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_contract, add_door, add_facility, cli


def cancelled_site(site: Path) -> tuple[str, str]:
    """A yard with one cancelled booking and nothing else in the month."""

    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    status, out, err = cli(
        site,
        "--json",
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--kind",
        "live",
        "--start",
        "2026-03-02T10:00:00",
        "--end",
        "2026-03-02T11:00:00",
        "--door",
        door_id,
        "--allow-past",
    )
    assert status == 0, err
    appointment_id = __import__("json").loads(out)["id"]
    status, _, err = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "cancelled"
    )
    assert status == 0, err
    return facility_id, carrier_id


def draft(site: Path, facility_id: str, carrier_id: str) -> tuple[int, str, str]:
    """Draft the March invoice for the pair."""

    return cli(
        site,
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )


def test_a_cancelled_booking_is_not_billed(site: Path) -> None:
    facility_id, carrier_id = cancelled_site(site)

    status, _, err = draft(site, facility_id, carrier_id)

    assert status == 1
    assert "no completed visits" in err


def test_a_gate_arrival_on_a_cancelled_booking_is_not_billed(site: Path) -> None:
    facility_id, carrier_id = cancelled_site(site)
    cli(
        site,
        "gate",
        "record",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--trailer",
        "TRL-1",
        "--kind",
        "arrival",
        "--at",
        "2026-03-02T10:00:00",
    )

    status, _, _err = draft(site, facility_id, carrier_id)

    assert status == 1
