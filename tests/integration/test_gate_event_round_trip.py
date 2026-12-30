"""Gate events exported are gate events imported: the file a site writes is the file it loads.

`export visits` writes the pairing - arrival, departure, dwell - which is what a person
reads. The importer records events, so a visits file could never be loaded back. These take
`export gate-events` out of one site and into a database created from nothing, and check the
second site rebuilds the same stays.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_door, add_facility, cli, gate

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def test_the_file_carries_one_row_per_event(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    add_door(site, facility_id)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:00:00")
    gate(site, facility_id, carrier_id, "departure", "2026-03-02T16:00:00")
    target = tmp_path / "events.csv"

    status, _, err = cli(
        site, "export", "gate-events", "--out", str(target), "--facility", facility_id, *WINDOW
    )

    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert [row["kind"] for row in rows] == ["arrival", "departure"]
    assert set(rows[0]) == {
        "facility_id",
        "carrier_id",
        "trailer_number",
        "kind",
        "occurred_at",
        "appointment_id",
    }


def test_the_events_rebuild_the_same_stays(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    add_door(site, facility_id)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:00:00")
    gate(site, facility_id, carrier_id, "departure", "2026-03-02T16:00:00")
    status, out, err = cli(site, "--json", "gate", "visits", "--facility", facility_id, *WINDOW)
    assert status == 0, err
    before = json.loads(out)
    target = tmp_path / "events.csv"
    cli(site, "export", "gate-events", "--out", str(target), "--facility", facility_id, *WINDOW)

    # The same database, a different yard: the events are re-targeted at the site being
    # rebuilt, which is what a file from another database needs.
    second = add_facility(site, code="SOUTH")
    status, _, err = cli(site, "import", "gate-events", "--file", str(target), "--facility", second)
    assert status == 0, err

    status, out, err = cli(site, "--json", "gate", "visits", "--facility", second, *WINDOW)
    assert status == 0, err
    after = json.loads(out)
    assert [(row["trailer_number"], row["dwell_minutes"]) for row in after] == [
        (row["trailer_number"], row["dwell_minutes"]) for row in before
    ]


def test_a_correction_travels_with_the_events(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    add_door(site, facility_id)
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:00:00")
    gate(site, facility_id, carrier_id, "departure", "2026-03-02T16:00:00")
    cli(
        site,
        "gate",
        "correct",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--trailer",
        "TRL-1",
        "--at",
        "2026-03-02T18:00:00",
    )
    target = tmp_path / "events.csv"
    cli(site, "export", "gate-events", "--out", str(target), "--facility", facility_id, *WINDOW)

    second = add_facility(site, code="SOUTH")
    status, _, err = cli(site, "import", "gate-events", "--file", str(target), "--facility", second)
    assert status == 0, err

    status, out, err = cli(site, "--json", "gate", "visits", "--facility", second, *WINDOW)
    assert status == 0, err
    (visit,) = json.loads(out)
    # Keyed at 18:00 on the site's clock, which the visit carries as 16:00Z.
    assert visit["departure_at"].startswith("2026-03-02T16:00:00")


def test_a_window_with_no_events_writes_only_the_header(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    target = tmp_path / "events.csv"

    status, _, err = cli(
        site, "export", "gate-events", "--out", str(target), "--facility", facility_id, *WINDOW
    )

    assert status == 0, err
    assert target.read_text(encoding="utf-8").strip() == (
        "facility_id,carrier_id,trailer_number,kind,occurred_at,appointment_id"
    )
