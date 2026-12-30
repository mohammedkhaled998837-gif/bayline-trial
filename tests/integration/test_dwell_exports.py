"""The dwell and exposure reports as files: how long trailers stayed, and what is accruing.

A carrier conversation about dwell starts with a file, and so does the weekly call about the
trailers still standing on the yard. These run `report dwell --export` and `report exposure
--export` over the fixtures the tables are printed from, and check each file carries the rows
the JSON shows, including the rolled-up cut behind `--by-carrier`.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import arrived_site, cli


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def payload(text: str) -> object:
    """The JSON a `--json` run printed."""

    return json.loads(text)


# Three days after the standard arrival, so the free minutes are gone and money is accruing.
ACCRUING = "2026-03-05T10:00:00"


def test_dwell_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    target = tmp_path / "dwell.csv"

    status, out, err = cli(
        site,
        "report",
        "dwell",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-03-31T00:00:00",
        "--export",
        str(target),
    )

    assert status == 0, err
    assert "wrote dwell" in out
    (row,) = rows_of(target)
    assert row["carrier_id"] == carrier_id
    assert row["visits"] == "1"
    assert int(row["longest_dwell_minutes"]) >= 0


def test_the_dwell_file_agrees_with_the_table(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _appointment_id = arrived_site(site)
    target = tmp_path / "dwell.csv"
    window = ("--start", "2026-03-01T00:00:00", "--end", "2026-03-31T00:00:00")

    status, _, err = cli(
        site, "report", "dwell", "--facility", facility_id, *window, "--export", str(target)
    )
    assert status == 0, err
    status, out, err = cli(site, "--json", "report", "dwell", "--facility", facility_id, *window)
    assert status == 0, err
    (reported,) = payload(out)  # type: ignore[misc]
    (row,) = rows_of(target)
    assert int(row["visits"]) == reported["visits"]
    assert int(row["longest_dwell_minutes"]) == reported["longest_dwell_minutes"]
    assert int(row["average_dwell_minutes"]) == reported["average_dwell_minutes"]


def test_dwell_can_be_limited_to_one_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    target = tmp_path / "dwell.csv"

    status, _, err = cli(
        site,
        "report",
        "dwell",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-03-31T00:00:00",
        "--export",
        str(target),
    )

    assert status == 0, err
    assert {row["carrier_id"] for row in rows_of(target)} == {carrier_id}


def test_exposure_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    as_of = ACCRUING
    target = tmp_path / "exposure.csv"

    status, _, err = cli(
        site,
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--export",
        str(target),
    )

    assert status == 0, err
    rows = rows_of(target)
    assert rows
    assert {row["carrier_id"] for row in rows} == {carrier_id}
    assert all(row["trailer_number"] for row in rows)
    assert sum(int(row["accrued_cents"]) for row in rows) > 0


def test_the_rolled_up_exposure_file_matches_the_detail(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _appointment_id = arrived_site(site)
    as_of = ACCRUING
    detail = tmp_path / "exposure.csv"
    rolled = tmp_path / "exposure-by-carrier.csv"

    status, _, err = cli(
        site,
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--export",
        str(detail),
    )
    assert status == 0, err
    status, _, err = cli(
        site,
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--by-carrier",
        "--export",
        str(rolled),
    )
    assert status == 0, err
    (row,) = rows_of(rolled)
    assert row["carrier_id"] == carrier_id
    assert int(row["trailers"]) == len(rows_of(detail))
    assert int(row["accrued_cents"]) == sum(int(line["accrued_cents"]) for line in rows_of(detail))
    assert int(row["billable_minutes"]) == sum(
        int(line["billable_minutes"]) for line in rows_of(detail)
    )


def test_a_yard_with_nothing_standing_writes_only_the_header(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _appointment_id = arrived_site(site)
    target = tmp_path / "exposure.csv"

    status, _, err = cli(
        site,
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-01T00:00:00",
        "--export",
        str(target),
    )

    assert status == 0, err
    assert rows_of(target) == []
    assert target.read_text(encoding="utf-8").strip() == (
        "trailer_number,carrier_id,arrival_at,dwell_minutes,billable_minutes,accrued_cents"
    )
