"""Draft invoices that nobody has issued are money the site has not asked for.

A draft bills nothing and it is invisible on every report that reads issued invoices. One
that sits for a week or more is work already done and never charged, so it gets its own
list, oldest first.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    add_carrier,
    add_contract,
    add_door,
    add_facility,
    book,
    cli,
    draft_invoice,
    record_gate,
)


def drafted(site: Path) -> tuple[str, str]:
    """A facility with a completed visit and a draft invoice nobody has issued."""

    facility_id = add_facility(site)
    carrier_id = add_carrier(site, code="ACME")
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)
    for status in ("confirmed", "checked_in"):
        cli(site, "appointment", "advance", "--id", appointment_id, "--status", status)
    for kind, at in (
        ("arrival", "2026-03-02T10:00:00"),
        ("departure", "2026-03-03T12:00:00"),
    ):
        record_gate(site, facility_id, carrier_id, kind=kind, at=at, appointment_id=appointment_id)
    _, out = draft_invoice(site, facility_id, carrier_id)
    return facility_id, json.loads(out)["number"]


def stale(site: Path, facility_id: str, *extra: str) -> list[dict[str, object]]:
    """The stale-draft report as JSON."""

    status, out, err = cli(
        site,
        "--json",
        "report",
        "stale-drafts",
        "--facility",
        facility_id,
        "--as-of",
        "2027-01-10T00:00:00",
        *extra,
    )
    assert status == 0, err
    return json.loads(out)


def test_a_draft_older_than_the_patience_is_listed(site: Path) -> None:
    facility_id, number = drafted(site)

    (row,) = stale(site, facility_id)

    assert row["number"] == number
    assert row["carrier_code"] == "ACME"
    assert row["age_days"] > 7
    assert row["total_cents"] > 0


def test_a_draft_inside_the_patience_is_left_off(site: Path) -> None:
    facility_id, _number = drafted(site)

    assert stale(site, facility_id, "--days", "60") == []


def test_an_issued_invoice_is_never_listed(site: Path) -> None:
    facility_id, number = drafted(site)
    _, out, _ = cli(site, "--json", "invoice", "list", "--facility", facility_id)
    invoice_id = json.loads(out)[0]["id"]
    status, _, err = cli(site, "invoice", "issue", "--id", invoice_id)
    assert status == 0, err

    assert stale(site, facility_id) == []
    assert number not in [row["number"] for row in stale(site, facility_id, "--days", "0")]
