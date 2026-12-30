"""A site's standing setup, copied to the next yard.

The rate cards and the doors are the two things a second facility needs before it
can schedule anything, and both are quoted from the first site's paperwork. These
tests run `export contracts` and `export doors` out to a file, retarget the file at
the second facility the way an operator would, and load it back through the real
importers, so the columns and the cell formats the two sides agree on are checked
by the commands themselves rather than by reading the headers twice.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import (
    add_carrier,
    add_contract,
    add_door,
    add_facility,
    cli,
    site_ids,
)


def exported(site: Path, target: Path, *arguments: str) -> str:
    """Run one export into a file and return the text it wrote."""

    status, _, err = cli(site, "export", *arguments, "--out", str(target))
    assert status == 0, err
    return target.read_text(encoding="utf-8")


def retargeted(text: str, facility_id: str) -> str:
    """Point every row of a file at another facility, as a site retargets a sheet."""

    reader = csv.DictReader(io.StringIO(text))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=reader.fieldnames or [])
    writer.writeheader()
    for row in reader:
        row["facility_id"] = facility_id
        writer.writerow(row)
    return buffer.getvalue()


def imported(site: Path, kind: str, text: str, tmp_path: Path) -> dict[str, object]:
    """Write a CSV and run the matching importer over it, returning its report."""

    path = tmp_path / f"{kind}.csv"
    path.write_text(text, encoding="utf-8")
    status, out, err = cli(site, "--json", "import", kind, "--file", str(path))
    assert status == 0, err
    return json.loads(out)


def contract_rows(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The contracts at a facility, as the CLI reports them."""

    _, out, _ = cli(site, "--json", "contract", "list", "--facility", facility_id)
    return json.loads(out)


def door_rows(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The doors at a facility, as the CLI reports them."""

    _, out, _ = cli(site, "--json", "door", "list", "--facility", facility_id)
    return json.loads(out)


def test_a_rate_card_can_be_loaded_at_the_next_yard(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    add_contract(site, facility_id, carrier_id, cap="300.00")
    second = add_facility(site, code="SOUTH")

    text = exported(site, tmp_path / "north.csv", "contracts", "--facility", facility_id)
    (source,) = list(csv.DictReader(io.StringIO(text)))
    assert source["code"] == "STD"
    assert source["per_diem"] == "50.00"
    assert source["max_per_diem"] == "300.00"
    assert source["increment_minutes"] == "1440"
    assert source["free_minutes"] == "120"
    assert source["effective_from"].endswith("Z")

    report = imported(site, "contracts", retargeted(text, second), tmp_path)
    assert report["accepted"] == 1, report

    (landed,) = contract_rows(site, second)
    assert landed["status"] == "draft"
    assert landed["code"] == "STD"
    assert landed["carrier_id"] == carrier_id
    assert landed["free_minutes"] == 120
    assert landed["per_diem_rate_cents"] == 5000
    assert landed["per_diem_increment_minutes"] == 1440
    assert landed["max_per_diem_cents"] == 30000


def test_a_rate_card_with_no_cap_carries_an_empty_cap_cell(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    add_contract(site, facility_id, carrier_id)
    second = add_facility(site, code="SOUTH")

    text = exported(site, tmp_path / "north.csv", "contracts", "--facility", facility_id)
    (source,) = list(csv.DictReader(io.StringIO(text)))
    assert source["max_per_diem"] == ""

    report = imported(site, "contracts", retargeted(text, second), tmp_path)
    assert report["accepted"] == 1, report
    (landed,) = contract_rows(site, second)
    assert landed["max_per_diem_cents"] is None


def test_the_rate_sheet_can_be_narrowed_to_one_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    other = add_carrier(site, code="OTHER")
    add_contract(site, facility_id, carrier_id)
    add_contract(site, facility_id, other)

    everyone = exported(site, tmp_path / "all.csv", "contracts", "--facility", facility_id)
    assert len(list(csv.DictReader(io.StringIO(everyone)))) == 2

    mine = exported(
        site, tmp_path / "mine.csv", "contracts", "--facility", facility_id, "--carrier", other
    )
    (row,) = list(csv.DictReader(io.StringIO(mine)))
    assert row["carrier_id"] == other


def test_the_doors_come_across_with_their_limit_and_hazmat_flag(site: Path, tmp_path: Path) -> None:
    facility_id, _ = site_ids(site)
    add_door(site, facility_id, code="DOCK-1")
    status, _, err = cli(
        site,
        "door",
        "add",
        "--facility",
        facility_id,
        "--code",
        "YARD-2",
        "--kind",
        "yard",
        "--trailer-limit-ft",
        "28",
        "--hazmat",
    )
    assert status == 0, err
    second = add_facility(site, code="SOUTH")

    text = exported(site, tmp_path / "doors.csv", "doors", "--facility", facility_id)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert [row["code"] for row in rows] == ["DOCK-1", "YARD-2"]
    assert [row["hazmat_allowed"] for row in rows] == ["no", "yes"]
    assert [row["trailer_limit_ft"] for row in rows] == ["53", "28"]

    report = imported(site, "doors", retargeted(text, second), tmp_path)
    assert report["accepted"] == 2, report

    landed = door_rows(site, second)
    assert [(door["code"], door["kind"]) for door in landed] == [
        ("DOCK-1", "dock"),
        ("YARD-2", "yard"),
    ]
    assert [door["trailer_limit_ft"] for door in landed] == [53, 28]
    assert [door["hazmat_allowed"] for door in landed] == [False, True]


def test_an_empty_site_writes_a_header_and_no_rows(site: Path, tmp_path: Path) -> None:
    facility_id, _ = site_ids(site)

    text = exported(site, tmp_path / "doors.csv", "doors", "--facility", facility_id)
    assert text.splitlines() == ["facility_id,code,kind,trailer_limit_ft,hazmat_allowed"]

    report = imported(site, "doors", text, tmp_path)
    assert report["accepted"] == 0
    assert report["rejected"] == 0
    assert report["partial"] is False


def test_the_sheet_says_where_it_went(site: Path, tmp_path: Path) -> None:
    facility_id, _ = site_ids(site)
    target = tmp_path / "nested" / "doors.csv"

    status, out, err = cli(
        site, "--json", "export", "doors", "--facility", facility_id, "--out", str(target)
    )
    assert status == 0, err
    assert json.loads(out)["written"] == str(target)
    assert target.exists()

    # The file is already there, so replacing it is the operator's call.
    status, out, err = cli(
        site, "export", "doors", "--facility", facility_id, "--out", str(target), "--force"
    )
    assert status == 0, err
    assert out == f"wrote {target}\n"
