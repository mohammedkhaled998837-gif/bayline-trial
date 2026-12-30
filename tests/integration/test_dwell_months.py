"""Dwell cut by month: was the yard better last month than this one?

`report dwell --by-month` reads the same visits the window reads and counts each calendar
month the trailer arrived in, so a site arguing with a carrier can say which month moved
without the months becoming a second calculation.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import (
    add_contract,
    add_door,
    book_at,
    cli,
    record_gate,
    site_ids,
)

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-05-01T00:00:00")


def stay(
    site: Path,
    facility_id: str,
    carrier_id: str,
    door_id: str,
    *,
    trailer: str,
    start: str,
    end: str,
) -> None:
    """Book a window, confirm it, and record one trailer's arrival and departure."""

    status, out, err = book_at(
        site, facility_id, carrier_id, door_id=door_id, start=start, end=end, as_json=True
    )
    assert status == 0, err
    appointment_id = json.loads(out)["id"]
    cli(site, "appointment", "advance", "--id", appointment_id, "--status", "confirmed")
    cli(site, "appointment", "advance", "--id", appointment_id, "--status", "checked_in")
    for kind, at in (("arrival", start), ("departure", end)):
        status, _, err = record_gate(
            site,
            facility_id,
            carrier_id,
            trailer=trailer,
            kind=kind,
            at=at,
            appointment_id=appointment_id,
        )
        assert status == 0, err


def two_months(site: Path) -> tuple[str, str]:
    """One carrier with a two-hour stay in March and a six-hour stay in April."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    stay(
        site,
        facility_id,
        carrier_id,
        door_id,
        trailer="TRL-1",
        start="2026-03-02T10:00:00",
        end="2026-03-02T12:00:00",
    )
    stay(
        site,
        facility_id,
        carrier_id,
        door_id,
        trailer="TRL-2",
        start="2026-04-06T08:00:00",
        end="2026-04-06T14:00:00",
    )
    return facility_id, carrier_id


def dwell(
    site: Path, facility_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run the dwell report over the two months under test."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "dwell",
        "--facility",
        facility_id,
        *WINDOW,
        *arguments,
    )


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def test_each_month_is_counted_on_its_own(site: Path) -> None:
    facility_id, carrier_id = two_months(site)

    status, out, err = dwell(site, facility_id, "--by-month", as_json=True)

    assert status == 0, err
    rows = json.loads(out)
    assert [(row["month_start"], row["visits"]) for row in rows] == [
        ("2026-03-01", 1),
        ("2026-04-01", 1),
    ]
    assert rows[0]["longest_dwell_minutes"] == 120
    assert rows[1]["longest_dwell_minutes"] == 360
    assert {row["carrier_id"] for row in rows} == {carrier_id}


def test_the_months_hold_every_visit_the_window_counts(site: Path) -> None:
    facility_id, _carrier_id = two_months(site)

    status, out, err = dwell(site, facility_id, "--by-month", as_json=True)
    assert status == 0, err
    months = json.loads(out)
    status, out, err = dwell(site, facility_id, as_json=True)
    assert status == 0, err
    (whole,) = json.loads(out)
    assert sum(row["visits"] for row in months) == whole["visits"]
    assert sum(row["open_visits"] for row in months) == whole["open_visits"]


def test_the_month_cut_reads_as_a_table(site: Path) -> None:
    facility_id, _carrier_id = two_months(site)

    status, out, err = dwell(site, facility_id, "--by-month")

    assert status == 0, err
    assert out.splitlines()[0].split() == [
        "MONTH",
        "CARRIER",
        "VISITS",
        "AVG",
        "MIN",
        "LONGEST",
        "MIN",
        "OPEN",
    ]
    assert "2026-03" in out
    assert "2026-04" in out


def test_the_month_cut_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = two_months(site)
    target = tmp_path / "dwell-months.csv"

    status, _, err = dwell(site, facility_id, "--by-month", "--export", str(target))

    assert status == 0, err
    rows = rows_of(target)
    assert [row["month_start"] for row in rows] == ["2026-03-01", "2026-04-01"]
    assert {row["carrier_id"] for row in rows} == {carrier_id}
    assert [row["longest_dwell_minutes"] for row in rows] == ["120", "360"]


def test_one_carrier_can_be_followed_across_the_months(site: Path) -> None:
    facility_id, carrier_id = two_months(site)

    status, out, err = dwell(site, facility_id, "--by-month", "--carrier", carrier_id, as_json=True)

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 2
    assert {row["carrier_id"] for row in rows} == {carrier_id}


def test_a_month_nobody_arrived_in_does_not_appear(site: Path) -> None:
    facility_id, _carrier_id = two_months(site)

    status, out, err = dwell(site, facility_id, "--by-month", as_json=True)

    assert status == 0, err
    months = {row["month_start"] for row in json.loads(out)}
    assert "2026-05-01" not in months
