"""The chase list: trailers already past their free time and still in the yard.

The exposure report prices every trailer standing on the site, including the ones still
inside their free time and therefore worth nothing yet. This report keeps only the ones
already costing their carrier money, puts the contract's free time beside the dwell so
the figure can be argued with, and lists the furthest past free time first.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import arrived_site, cli, record_gate

# Three days after the standard arrival: the 120 free minutes are long gone.
ACCRUING = "2026-03-05T10:00:00"


def overstay(site: Path, facility_id: str, *extra: str) -> list[dict[str, object]]:
    """The overstay report as JSON."""

    status, out, err = cli(
        site,
        "--json",
        "report",
        "overstay",
        "--facility",
        facility_id,
        "--as-of",
        ACCRUING,
        *extra,
    )
    assert status == 0, err
    return json.loads(out)


def test_a_trailer_past_its_free_time_is_listed(site: Path) -> None:
    facility_id, _carrier_id, _appointment_id = arrived_site(site)

    (row,) = overstay(site, facility_id)

    assert row["free_minutes"] == 120
    assert row["minutes_over_free"] > 0
    assert row["accrued_cents"] > 0


def test_a_trailer_still_inside_its_free_time_is_not_listed(site: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    status, _, err = record_gate(
        site, facility_id, carrier_id, trailer="TRL-FRESH", kind="arrival", at="2026-03-05T09:30:00"
    )
    assert status == 0, err

    rows = overstay(site, facility_id)

    assert [row["trailer_number"] for row in rows] == ["TRL-1"]


def test_the_furthest_past_free_time_comes_first(site: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    status, _, err = record_gate(
        site, facility_id, carrier_id, trailer="TRL-EARLY", kind="arrival", at="2026-03-01T10:00:00"
    )
    assert status == 0, err

    rows = overstay(site, facility_id)

    assert [row["trailer_number"] for row in rows] == ["TRL-EARLY", "TRL-1"]
    assert rows[0]["minutes_over_free"] > rows[1]["minutes_over_free"]


def test_a_trailer_with_no_contract_is_left_off_the_list(site: Path) -> None:
    """A stay nobody can price cannot be called an overstay either."""

    facility_id, _carrier_id, _appointment_id = arrived_site(site)

    rows = overstay(site, facility_id, "--carrier", "car_does_not_exist")

    assert rows == []


def test_the_list_can_be_written_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    target = tmp_path / "overstay.csv"

    status, _, err = cli(
        site,
        "report",
        "overstay",
        "--facility",
        facility_id,
        "--as-of",
        ACCRUING,
        "--export",
        str(target),
    )

    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    (row,) = rows
    assert row["trailer_number"] == "TRL-1"
    assert row["carrier_id"] == carrier_id
    assert row["free_minutes"] == "120"
    assert int(row["minutes_over_free"]) > 0
