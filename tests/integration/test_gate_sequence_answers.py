"""A departure that cannot be paired says which of the three things went wrong.

A departure needs an arrival. When it has none the operator can be told three different
things - the trailer never arrived, its arrival was keyed later than the departure, or it
already left and a second stay needs its own arrival - and telling them all as "no recorded
arrival" sends them hunting for a row that is already on the screen. These check the three
answers name the times they found.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_carrier, add_facility, cli


def site_ids(site: Path) -> tuple[str, str]:
    """A facility and a carrier with no other fixtures on them."""

    # A site on UTC, so the times below are the ones the refusals name back.
    return add_facility(site, zone="UTC"), add_carrier(site)


def gate(
    site: Path, facility_id: str, carrier_id: str, kind: str, at: str, trailer: str
) -> tuple[int, str, str]:
    """Record one gate event for one trailer."""

    return cli(
        site,
        "gate",
        "record",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--trailer",
        trailer,
        "--kind",
        kind,
        "--at",
        at,
    )


def test_a_trailer_that_never_arrived_is_told_so(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)

    status, _, err = gate(site, facility_id, carrier_id, "departure", "2026-03-02T09:00:00", "T9")

    assert status == 1
    assert "without a recorded arrival" in err
    assert "2026-03-02T09:00:00" in err


def test_an_arrival_keyed_later_than_the_departure_names_both_times(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    status, _, err = gate(site, facility_id, carrier_id, "arrival", "2026-03-02T12:00:00", "T1")
    assert status == 0, err

    status, _, err = gate(site, facility_id, carrier_id, "departure", "2026-03-02T08:00:00", "T1")

    assert status == 1
    assert "before its arrival at 2026-03-02T12:00:00+00:00" in err
    assert "departed at 2026-03-02T08:00:00+00:00" in err
    assert "correct the departure" in err


def test_a_trailer_that_already_left_is_told_when(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:00:00", "T2")
    status, _, err = gate(site, facility_id, carrier_id, "departure", "2026-03-02T14:00:00", "T2")
    assert status == 0, err

    status, _, err = gate(site, facility_id, carrier_id, "departure", "2026-03-02T18:00:00", "T2")

    assert status == 1
    assert "already left at 2026-03-02T14:00:00+00:00" in err
    assert "record a new arrival" in err


def test_a_trailer_that_came_back_can_leave_again(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:00:00", "T3")
    gate(site, facility_id, carrier_id, "departure", "2026-03-02T14:00:00", "T3")
    status, _, err = gate(site, facility_id, carrier_id, "arrival", "2026-03-04T09:00:00", "T3")
    assert status == 0, err

    status, _, err = gate(site, facility_id, carrier_id, "departure", "2026-03-04T15:00:00", "T3")

    assert status == 0, err


def test_the_two_stays_are_counted_separately(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:00:00", "T4")
    gate(site, facility_id, carrier_id, "departure", "2026-03-02T14:00:00", "T4")
    gate(site, facility_id, carrier_id, "arrival", "2026-03-04T09:00:00", "T4")
    gate(site, facility_id, carrier_id, "departure", "2026-03-04T15:00:00", "T4")

    status, out, err = cli(
        site,
        "--json",
        "gate",
        "visits",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-03-31T00:00:00",
    )

    assert status == 0, err
    assert out.count('"trailer_number": "T4"') == 2


def test_a_refused_departure_leaves_the_yard_as_it_was(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T12:00:00", "T5")

    gate(site, facility_id, carrier_id, "departure", "2026-03-02T08:00:00", "T5")

    status, out, err = cli(
        site,
        "--json",
        "gate",
        "visits",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-03-31T00:00:00",
    )
    assert status == 0, err
    assert '"departure_at": null' in out
