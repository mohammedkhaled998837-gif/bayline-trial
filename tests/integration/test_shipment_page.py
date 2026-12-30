"""`shipment show`: the load, and what the schedule has for it.

A carrier calls about one reference and the desk has to answer with the freight
facts and the window it is booked into, not with a list row and a second query.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli


def add_load(site: Path, facility_id: str, carrier_id: str, *extra: str) -> str:
    """Register a shipment and return its identifier."""

    status, out, err = bayline_cli.cli(
        site,
        "--json",
        "shipment",
        "add",
        *bayline_cli.site_flags(facility_id, carrier_id),
        *extra,
    )
    assert status == 0, err
    return json.loads(out)["id"]


def test_the_page_shows_the_freight_and_its_booking(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    shipment_id = add_load(
        site,
        facility_id,
        carrier_id,
        "--reference",
        "REF-9",
        "--direction",
        "inbound",
        "--trailer",
        "TRL-9",
        "--pieces",
        "24",
        "--weight-lb",
        "18000",
    )
    status, _, err = bayline_cli.book_at(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        shipment_id=shipment_id,
        start="2026-03-02T10:00:00",
        end="2026-03-02T11:00:00",
    )
    assert status == 0, err

    status, page, err = bayline_cli.cli(site, "shipment", "show", "--id", shipment_id)

    assert status == 0, err
    assert page.startswith(f"shipment REF-9 ({shipment_id})")
    assert "trailer   TRL-9" in page
    assert "weight    18000 lb" in page
    assert "pieces    24" in page
    assert "START" in page and "STATUS" in page


def test_a_load_with_nothing_booked_says_so(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    shipment_id = add_load(
        site,
        facility_id,
        carrier_id,
        "--reference",
        "REF-1",
        "--direction",
        "outbound",
        "--trailer",
        "TRL-1",
    )

    status, page, err = bayline_cli.cli(site, "shipment", "show", "--id", shipment_id)

    assert status == 0, err
    assert "nothing booked for this load yet" in page
