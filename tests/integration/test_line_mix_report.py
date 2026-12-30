"""What each kind of invoice line billed in a period.

A site sets its detention terms without knowing how much of the bill the detention is.
This reads the stored lines and answers that, leaving void invoices out because they were
never charged.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_contract, add_door, cli, issued_invoice, site_ids

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def billed_site(site: Path) -> tuple[str, str]:
    """A facility with one issued invoice for a completed visit."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    return facility_id, issued_invoice(site, facility_id, carrier_id, door_id)


def lines(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The line mix for the March window, as JSON."""

    status, out, err = cli(site, "--json", "report", "lines", "--facility", facility_id, *WINDOW)
    assert status == 0, err
    return json.loads(out)


def test_the_lines_are_grouped_by_kind(site: Path) -> None:
    facility_id, _invoice_id = billed_site(site)

    rows = lines(site, facility_id)

    assert rows
    assert all(row["kind"] for row in rows)
    assert sum(int(row["amount_cents"]) for row in rows) > 0


def test_a_void_invoice_is_left_out(site: Path) -> None:
    facility_id, invoice_id = billed_site(site)
    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err

    assert lines(site, facility_id) == []


def test_a_period_with_nothing_billed_has_no_lines(site: Path) -> None:
    facility_id, _invoice_id = billed_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "lines",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2026-02-01T00:00:00",
    )

    assert status == 0, err
    assert json.loads(out) == []


def test_the_mix_can_be_written_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _invoice_id = billed_site(site)
    target = tmp_path / "lines.csv"

    status, _, err = cli(
        site,
        "report",
        "lines",
        "--facility",
        facility_id,
        *WINDOW,
        "--export",
        str(target),
    )

    assert status == 0, err
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "kind,lines,minutes,amount_cents"
    assert len(lines) > 1
