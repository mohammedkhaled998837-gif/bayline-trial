"""Credit notes raised in a period, earliest first.

A statement shows credits as a running line; this is the list on its own, with the invoice
each note reduced and the reason it was given, which is what a site reads before it decides
whether it is giving away too much.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def credited(site: Path) -> tuple[str, str, str]:
    """An issued invoice with one credit note against it."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "late door",
        "--raised-at",
        "2026-03-05T00:00:00",
    )
    assert status == 0, err
    return facility_id, invoice_id, json.loads(out)["id"]


def credits(site: Path, facility_id: str, *extra: str) -> list[dict[str, object]]:
    """The credit report as JSON."""

    status, out, err = cli(
        site, "--json", "report", "credits", "--facility", facility_id, *WINDOW, *extra
    )
    assert status == 0, err
    return json.loads(out)


def test_a_credit_note_is_listed_with_its_invoice_and_reason(site: Path) -> None:
    facility_id, _invoice_id, _note_id = credited(site)

    (row,) = credits(site, facility_id)

    assert row["carrier_code"] == "ACME"
    assert row["amount_cents"] == 1000
    assert row["reason"] == "late door"
    assert row["invoice_number"].startswith("NORTH-")


def test_a_reversed_note_stays_on_the_list_with_its_moment(site: Path) -> None:
    facility_id, _invoice_id, note_id = credited(site)
    status, _, err = cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong")
    assert status == 0, err

    (row,) = credits(site, facility_id)

    assert row["reversed_at"] is not None


def test_a_note_raised_outside_the_window_is_left_off(site: Path) -> None:
    facility_id, _invoice_id, _note_id = credited(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "credits",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2026-02-01T00:00:00",
    )

    assert status == 0, err
    assert json.loads(out) == []


def test_the_notes_can_be_totalled_by_reason(site: Path) -> None:
    facility_id, _invoice_id, _note_id = credited(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "credits",
        "--facility",
        facility_id,
        *WINDOW,
        "--by-reason",
    )

    assert status == 0, err
    (row,) = json.loads(out)
    assert row["reason"] == "late door"
    assert row["notes"] == 1
    assert row["amount_cents"] == 1000


def test_two_reasons_are_kept_apart(site: Path) -> None:
    facility_id, invoice_id, _note_id = credited(site)
    status, _, err = cli(
        site,
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "damaged pallet",
        "--raised-at",
        "2026-03-06T00:00:00",
    )
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "report",
        "credits",
        "--facility",
        facility_id,
        *WINDOW,
        "--by-reason",
    )

    assert status == 0, err
    rows = json.loads(out)
    assert [row["reason"] for row in rows] == ["late door", "damaged pallet"]
    assert [row["notes"] for row in rows] == [1, 1]
