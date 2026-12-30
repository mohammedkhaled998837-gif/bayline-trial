"""The scorecard cut by month: is a carrier getting better, or was that one bad week?

A single window cannot answer it, so `report scorecard --by-month` scores each calendar month
from the same rows the window scores. These check the months add up to the window, that a month
nobody booked in does not appear, and that the file and the JSON agree with the table.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import (
    add_contract,
    add_door,
    book_and_advance,
    cli,
    gate,
    site_ids,
)

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-05-01T00:00:00")


def two_months(site: Path) -> tuple[str, str]:
    """One carrier with a kept booking in March and a cancelled one in April."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    march = book_and_advance(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        start="2026-03-02T10:00:00",
        end="2026-03-02T11:00:00",
    )
    gate(site, facility_id, carrier_id, "arrival", "2026-03-02T10:05:00", appointment_id=march)
    for status in ("checked_in", "at_door", "completed"):
        code, _, failure = cli(site, "appointment", "advance", "--id", march, "--status", status)
        assert code == 0, failure
    book_and_advance(
        site,
        facility_id,
        carrier_id,
        "cancelled",
        door_id=door_id,
        start="2026-04-06T10:00:00",
        end="2026-04-06T11:00:00",
    )
    return facility_id, carrier_id


def scorecard(
    site: Path, facility_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run the scorecard over the two months under test."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "scorecard",
        "--facility",
        facility_id,
        *WINDOW,
        *arguments,
    )


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def test_the_months_are_scored_one_by_one(site: Path) -> None:
    facility_id, carrier_id = two_months(site)

    status, out, err = scorecard(site, facility_id, "--by-month", as_json=True)

    assert status == 0, err
    rows = json.loads(out)
    assert [(row["month_start"], row["booked"]) for row in rows] == [
        ("2026-03-01", 1),
        ("2026-04-01", 1),
    ]
    assert rows[0]["completed"] == 1
    assert rows[0]["cancelled"] == 0
    assert rows[1]["completed"] == 0
    assert rows[1]["cancelled"] == 1
    assert {row["carrier_id"] for row in rows} == {carrier_id}


def test_the_months_add_up_to_the_window(site: Path) -> None:
    facility_id, _carrier_id = two_months(site)

    status, out, err = scorecard(site, facility_id, "--by-month", as_json=True)
    assert status == 0, err
    months = json.loads(out)
    status, out, err = scorecard(site, facility_id, as_json=True)
    assert status == 0, err
    (whole,) = json.loads(out)
    for field in ("booked", "completed", "cancelled", "no_shows", "late_arrivals"):
        assert sum(row[field] for row in months) == whole[field]


def test_the_month_cut_reads_as_a_table(site: Path) -> None:
    facility_id, _carrier_id = two_months(site)

    status, out, err = scorecard(site, facility_id, "--by-month")

    assert status == 0, err
    lines = out.splitlines()
    assert lines[0].split() == [
        "MONTH",
        "CARRIER",
        "BOOKED",
        "KEPT",
        "KEPT",
        "%",
        "CANCELLED",
        "NO-SHOW",
        "LATE",
    ]
    assert "2026-03" in out
    assert "2026-04" in out


def test_the_month_cut_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = two_months(site)
    target = tmp_path / "scorecard-months.csv"

    status, _, err = scorecard(site, facility_id, "--by-month", "--export", str(target))

    assert status == 0, err
    rows = rows_of(target)
    assert [row["month_start"] for row in rows] == ["2026-03-01", "2026-04-01"]
    assert {row["carrier_id"] for row in rows} == {carrier_id}
    assert int(rows[0]["completion_basis_points"]) == 10000
    assert int(rows[1]["completion_basis_points"]) == 0


def test_one_carrier_can_be_followed_across_the_months(site: Path) -> None:
    facility_id, carrier_id = two_months(site)

    status, out, err = scorecard(
        site, facility_id, "--by-month", "--carrier", carrier_id, as_json=True
    )

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 2
    assert {row["carrier_id"] for row in rows} == {carrier_id}


def test_the_month_cut_refuses_the_page_it_cannot_write(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id = two_months(site)
    target = tmp_path / "scorecard.txt"

    status, _, err = scorecard(site, facility_id, "--by-month", "--out", str(target))

    assert status != 0
    assert "--by-month" in err
    assert not target.exists()
