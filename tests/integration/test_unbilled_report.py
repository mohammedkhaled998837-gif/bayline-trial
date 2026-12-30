"""Stays that finished and were never billed.

The site did the work, the trailer left, and no invoice line was ever raised for the visit.
That is the month's bill quietly short, and no report that reads invoices can see it.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    add_contract,
    add_door,
    cli,
    issued_invoice,
    record_gate,
    site_ids,
)

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def unbilled(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The unbilled report for the March window, as JSON."""

    status, out, err = cli(site, "--json", "report", "unbilled", "--facility", facility_id, *WINDOW)
    assert status == 0, err
    return json.loads(out)


def test_a_stay_nobody_billed_is_listed(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    add_contract(site, facility_id, carrier_id)
    record_gate(site, facility_id, carrier_id, kind="arrival", at="2026-03-02T10:00:00")
    status, _, err = record_gate(
        site, facility_id, carrier_id, kind="departure", at="2026-03-03T10:00:00"
    )
    assert status == 0, err

    (row,) = unbilled(site, facility_id)

    assert row["trailer_number"] == "TRL-1"
    assert row["carrier_code"] == "ACME"
    assert row["dwell_minutes"] == 1440


def test_a_stay_the_invoice_covered_is_left_off(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    issued_invoice(site, facility_id, carrier_id, door_id)

    assert unbilled(site, facility_id) == []


def test_a_trailer_still_on_site_is_left_off(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    add_contract(site, facility_id, carrier_id)
    record_gate(site, facility_id, carrier_id, kind="arrival", at="2026-03-02T10:00:00")

    assert unbilled(site, facility_id) == []


def test_the_list_can_be_written_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    add_contract(site, facility_id, carrier_id)
    record_gate(site, facility_id, carrier_id, kind="arrival", at="2026-03-02T10:00:00")
    record_gate(site, facility_id, carrier_id, kind="departure", at="2026-03-03T10:00:00")
    target = tmp_path / "unbilled.csv"

    status, _, err = cli(
        site,
        "report",
        "unbilled",
        "--facility",
        facility_id,
        *WINDOW,
        "--export",
        str(target),
    )

    assert status == 0, err
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "trailer_number,carrier_code,departure_at,dwell_minutes"
    assert "TRL-1,ACME" in lines[1]


def test_a_void_invoice_leaves_the_stay_unbilled_again(site: Path) -> None:
    """A bill that was taken back covers nothing, so the visit is owed again.

    The neighbouring money reports already read a void invoice as never charged: the tax
    report drops it and the detention roll-ups skip its lines. The unbilled list has to
    agree, or the site's shortfall disappears the moment a bill is voided.
    """

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    invoice_id = issued_invoice(site, facility_id, carrier_id, door_id)
    assert unbilled(site, facility_id) == []

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err

    (row,) = unbilled(site, facility_id)
    assert row["trailer_number"] == "TRL-1"
    assert row["carrier_code"] == "ACME"
