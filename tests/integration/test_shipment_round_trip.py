"""Freight exported is freight imported: the load list survives the trip.

A site arrives with its freight in a spreadsheet and the importer has always been there; the
export side was missing, so the file could only go one way. These take a site's freight out
through the new export, load it into a second yard, and check the second yard has the same
loads with the same references, pieces and weights.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_facility, cli


def freight(site: Path, facility_id: str, carrier_id: str) -> None:
    """Two loads at one yard, one inbound and one outbound."""

    for reference, direction, pieces, weight in (
        ("LOAD-1", "inbound", "12", "8000"),
        ("LOAD-2", "outbound", "5", "3200"),
    ):
        status, _, err = cli(
            site,
            "shipment",
            "add",
            "--facility",
            facility_id,
            "--carrier",
            carrier_id,
            "--reference",
            reference,
            "--direction",
            direction,
            "--trailer",
            f"TRL-{reference[-1]}",
            "--pieces",
            pieces,
            "--weight-lb",
            weight,
        )
        assert status == 0, err


def shipments_of(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The loads a yard says it has."""

    status, out, err = cli(site, "--json", "shipment", "list", "--facility", facility_id)
    assert status == 0, err
    return json.loads(out)


def test_the_file_carries_the_columns_the_importer_reads(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    freight(site, facility_id, carrier_id)
    target = tmp_path / "shipments.csv"

    status, _, err = cli(
        site, "export", "shipments", "--out", str(target), "--facility", facility_id
    )

    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert [row["reference"] for row in rows] == ["LOAD-1", "LOAD-2"]
    assert set(rows[0]) == {
        "facility_id",
        "carrier_id",
        "reference",
        "direction",
        "trailer_number",
        "seal_number",
        "pieces",
        "weight_lb",
    }


def test_the_freight_moves_to_a_second_yard(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    freight(site, facility_id, carrier_id)
    target = tmp_path / "shipments.csv"
    cli(site, "export", "shipments", "--out", str(target), "--facility", facility_id)

    second = add_facility(site, code="SOUTH")
    text = target.read_text(encoding="utf-8").replace(facility_id, second)
    source = tmp_path / "shipments-second.csv"
    source.write_text(text, encoding="utf-8")
    status, out, err = cli(site, "import", "shipments", "--file", str(source))

    assert status == 0, err
    assert "accepted 2" in out
    moved = shipments_of(site, second)
    assert [(row["reference"], row["pieces"], row["weight_lb"]) for row in moved] == [
        (row["reference"], row["pieces"], row["weight_lb"])
        for row in shipments_of(site, facility_id)
    ]


def test_a_yard_with_no_freight_writes_only_the_header(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    target = tmp_path / "shipments.csv"

    status, _, err = cli(
        site, "export", "shipments", "--out", str(target), "--facility", facility_id
    )

    assert status == 0, err
    assert target.read_text(encoding="utf-8").strip() == (
        "facility_id,carrier_id,reference,direction,trailer_number,seal_number,pieces,weight_lb"
    )
