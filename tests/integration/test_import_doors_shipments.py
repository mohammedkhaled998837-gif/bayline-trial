"""Loading a site's doors and freight from the spreadsheets an operator has.

A new site arrives with a door list and a week of freight in Excel, not typed
one command at a time. Both imports follow the same contract as the others: a
good row lands, a bad row is named, and neither takes the other with it.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli

DOOR_HEADER = "facility_id,code,kind,trailer_limit_ft,hazmat_allowed"
SHIPMENT_HEADER = (
    "facility_id,carrier_id,reference,direction,trailer_number,seal_number,pieces,weight_lb"
)


def sheet(tmp_path: Path, name: str, header: str, *rows: str) -> Path:
    """A spreadsheet with the header the import expects and the rows given."""

    path = tmp_path / name
    path.write_text("\n".join((header, *rows)) + "\n", encoding="utf-8")
    return path


def load(site: Path, kind: str, source: Path) -> tuple[int, dict[str, object]]:
    status, out, _ = bayline_cli.cli(site, "--json", "import", kind, "--file", str(source))
    return status, json.loads(out)


def test_a_door_list_lands_and_a_duplicate_is_named(site: Path, tmp_path: Path) -> None:
    facility_id = bayline_cli.add_facility(site)
    source = sheet(
        tmp_path,
        "doors.csv",
        DOOR_HEADER,
        f"{facility_id},DOCK-1,dock,53,yes",
        f"{facility_id},YARD-1,yard,53,no",
        f"{facility_id},DOCK-1,dock,53,no",
    )

    status, report = load(site, "doors", source)

    assert status == 1
    assert report["accepted"] == 2
    assert report["rejected"] == 1
    _, listing, _ = bayline_cli.cli(site, "--json", "door", "list", "--facility", facility_id)
    doors = json.loads(listing)
    assert sorted(door["code"] for door in doors) == ["DOCK-1", "YARD-1"]
    assert next(door for door in doors if door["code"] == "DOCK-1")["hazmat_allowed"] is True


def test_a_freight_sheet_lands_with_its_numbers(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    source = sheet(
        tmp_path,
        "shipments.csv",
        SHIPMENT_HEADER,
        f"{facility_id},{carrier_id},REF-1,inbound,TRL-1,SEAL-9,24,18000",
        f"{facility_id},{carrier_id},REF-2,outbound,TRL-2,,,",
    )

    status, report = load(site, "shipments", source)

    assert status == 0
    assert report["accepted"] == 2
    _, listing, _ = bayline_cli.cli(site, "--json", "shipment", "list", "--facility", facility_id)
    shipments = {row["reference"]: row for row in json.loads(listing)}
    assert shipments["REF-1"]["pieces"] == 24
    assert shipments["REF-1"]["weight_lb"] == 18000
    assert shipments["REF-2"]["pieces"] == 0
    assert shipments["REF-2"]["seal_number"] is None


def test_a_shipment_row_with_a_bad_number_is_refused_alone(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    source = sheet(
        tmp_path,
        "shipments.csv",
        SHIPMENT_HEADER,
        f"{facility_id},{carrier_id},REF-1,inbound,TRL-1,,lots,18000",
        f"{facility_id},{carrier_id},REF-2,inbound,TRL-2,,10,9000",
    )

    status, report = load(site, "shipments", source)

    assert status == 1
    assert report["accepted"] == 1
    assert "pieces" in str(report["errors"])
