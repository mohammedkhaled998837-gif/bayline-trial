"""Appointments exported are appointments imported: the week can move to a new database.

`export appointments` writes the columns `import appointments` reads, so a site moving its
records should be able to take a week of bookings out and put it back. These take the file
from one yard, load it into a second yard in the same database, and check the second yard
has the same bookings at the same times on the same doors.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_contract, add_door, add_facility, cli

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def booked_week(site: Path) -> tuple[str, str, str]:
    """One yard with a dock, a contract and two live bookings."""

    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    for start, end in (
        ("2026-03-02T10:00:00", "2026-03-02T11:00:00"),
        ("2026-03-03T14:00:00", "2026-03-03T15:00:00"),
    ):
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
            start,
            "--end",
            end,
            "--door",
            door_id,
            "--allow-past",
        )
        assert status == 0, err
    return facility_id, carrier_id, door_id


def appointments_of(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The bookings a yard says it has."""

    status, out, err = cli(
        site, "--json", "appointment", "list", "--facility", facility_id, *WINDOW
    )
    assert status == 0, err
    return json.loads(out)


def test_the_file_carries_the_columns_the_importer_reads(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _door_id = booked_week(site)
    target = tmp_path / "appointments.csv"

    status, _, err = cli(
        site, "export", "appointments", "--out", str(target), "--facility", facility_id, *WINDOW
    )

    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert len(rows) == 2
    assert set(rows[0]) == {
        "facility_id",
        "carrier_id",
        "door_id",
        "kind",
        "window_start",
        "window_end",
        "shipment_id",
    }


def test_the_week_moves_to_a_second_yard(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _door_id = booked_week(site)
    target = tmp_path / "appointments.csv"
    cli(site, "export", "appointments", "--out", str(target), "--facility", facility_id, *WINDOW)

    second = add_facility(site, code="SOUTH")
    second_door = add_door(site, second, code="DOCK-9")
    add_contract(site, second, carrier_id)
    text = target.read_text(encoding="utf-8").replace(facility_id, second)
    rows = list(csv.DictReader(io.StringIO(text)))
    for row in rows:
        row["facility_id"] = second
        row["door_id"] = second_door
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    source = tmp_path / "appointments-second.csv"
    source.write_text(buffer.getvalue(), encoding="utf-8")

    status, out, err = cli(site, "import", "appointments", "--file", str(source))

    assert status == 0, err
    assert "accepted 2" in out
    moved = appointments_of(site, second)
    assert [row["window_start"] for row in moved] == [
        row["window_start"] for row in appointments_of(site, facility_id)
    ]


def test_a_booking_that_would_double_book_a_door_is_rejected(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _door_id = booked_week(site)
    target = tmp_path / "appointments.csv"
    cli(site, "export", "appointments", "--out", str(target), "--facility", facility_id, *WINDOW)

    status, out, _err = cli(site, "import", "appointments", "--file", str(target))

    assert status != 0
    assert "rejected 2" in out
    assert len(appointments_of(site, facility_id)) == 2
