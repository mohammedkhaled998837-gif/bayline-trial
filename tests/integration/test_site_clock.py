"""A command reads and prints the yard's clock, not the machine's.

The zone belongs to the site. An operator who never set one still gets the yard's own
time, which matters twice a year: Egypt moves its clocks at midnight on the last Friday
of April, so a stay that spans that night is an hour shorter than the clock on the wall
says. Read on UTC the same two times are an hour longer and the bill is one increment
too big: 230.00 where the contract bands give 220.00.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    add_carrier,
    add_door,
    add_facility,
    book_at,
    cli,
    record_gate,
)
from tests.support import payload

# 22:00 on the Thursday to 21:00 the next day: twenty-three hours on the wall clock and
# twenty-two of them real, because midnight turned into one in the morning in between.
ARRIVAL = "2026-04-23T22:00:00"
DEPARTURE = "2026-04-24T21:00:00"
APRIL = ("--start", "2026-04-01T00:00:00", "--end", "2026-05-01T00:00:00")


def cairo_yard(site: Path, *, zone: str | None = None) -> tuple[str, str]:
    """A yard in Cairo with one contract at 10.00 an hour and no free window."""

    facility_id = add_facility(site, zone="Africa/Cairo")
    carrier_id = add_carrier(site, code="ACME")
    door_id = add_door(site, facility_id)
    status, out, err = cli(
        site,
        "--json",
        "contract",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--code",
        "STD",
        "--from",
        "2026-02-01T00:00:00",
        "--free-minutes",
        "0",
        "--per-diem",
        "10.00",
        "--increment-minutes",
        "60",
    )
    assert status == 0, err
    cli(site, "contract", "activate", "--id", json.loads(out)["id"])
    book_at(site, facility_id, carrier_id, door_id=door_id, start=ARRIVAL, end=DEPARTURE, zone=zone)
    record_gate(site, facility_id, carrier_id, kind="arrival", at=ARRIVAL, zone=zone)
    record_gate(site, facility_id, carrier_id, kind="departure", at=DEPARTURE, zone=zone)
    return facility_id, carrier_id


def billed(
    site: Path, facility_id: str, carrier_id: str, zone: str | None = None
) -> tuple[int, int]:
    """The stay the gate reports, and the invoice total for it."""

    status, out, err = cli(site, "--json", "gate", "visits", "--facility", facility_id, *APRIL)
    assert status == 0, err
    (visit,) = payload(out)  # type: ignore[misc]
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        *APRIL,
    )
    assert status == 0, err
    return int(visit["dwell_minutes"]), int(payload(out)["total_cents"])  # type: ignore[index]


def test_a_stay_over_the_clock_change_is_billed_on_the_site_clock(site: Path) -> None:
    facility_id, carrier_id = cairo_yard(site)

    dwell, total = billed(site, facility_id, carrier_id)

    assert dwell == 22 * 60
    assert total == 22000


def test_the_same_times_read_on_utc_are_an_hour_longer(site: Path) -> None:
    facility_id, carrier_id = cairo_yard(site, zone="UTC")

    dwell, total = billed(site, facility_id, carrier_id)

    assert dwell == 23 * 60
    assert total == 23000


def test_the_visit_is_printed_on_the_site_clock(site: Path) -> None:
    facility_id, _carrier_id = cairo_yard(site)

    status, out, err = cli(site, "--json", "gate", "visits", "--facility", facility_id, *APRIL)

    assert status == 0, err
    (visit,) = payload(out)  # type: ignore[misc]
    assert visit["local_arrival_at"] == "2026-04-23T22:00:00+02:00"
    assert visit["arrival_at"].startswith("2026-04-23T20:00:00")

    status, page, err = cli(site, "gate", "visits", "--facility", facility_id, *APRIL)

    assert status == 0, err
    assert "2026-04-23T22:00:00+02:00" in page
    assert "2026-04-24T21:00:00+03:00" in page
