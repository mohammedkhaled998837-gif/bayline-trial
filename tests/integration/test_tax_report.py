"""Sales tax billed in a period, from the invoices that were actually charged.

A filing figure cannot include a void invoice (never charged) or a draft one (not charged
yet), and it follows the invoice's own billing period rather than the day it was issued.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    add_contract,
    add_door,
    cli,
    issued_invoice,
    site_ids,
)

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2026-04-01T00:00:00")


def taxed_site(site: Path) -> tuple[str, str]:
    """A facility with one issued invoice carrying 8.25 percent tax."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    return facility_id, issued_invoice(site, facility_id, carrier_id, door_id, tax_bps="825")


def tax(site: Path, facility_id: str) -> dict[str, int]:
    """The tax report for the March window, as JSON."""

    status, out, err = cli(site, "--json", "report", "tax", "--facility", facility_id, *WINDOW)
    assert status == 0, err
    return json.loads(out)


def test_a_billed_month_reports_the_tax_it_charged(site: Path) -> None:
    facility_id, _invoice_id = taxed_site(site)

    found = tax(site, facility_id)

    assert found["invoices"] == 1
    assert found["tax_cents"] > 0
    assert found["tax_cents"] < found["subtotal_cents"]


def test_a_void_invoice_is_left_out_of_the_figure(site: Path) -> None:
    facility_id, invoice_id = taxed_site(site)
    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err

    found = tax(site, facility_id)

    assert found == {
        "invoices": 0,
        "subtotal_cents": 0,
        "tax_cents": 0,
        "credited_tax_cents": 0,
        "net_tax_cents": 0,
    }


def test_a_period_with_nothing_billed_reports_zero(site: Path) -> None:
    facility_id, _invoice_id = taxed_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "tax",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2026-02-01T00:00:00",
    )

    assert status == 0, err
    assert json.loads(out)["tax_cents"] == 0


def test_the_figure_can_be_written_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _invoice_id = taxed_site(site)
    target = tmp_path / "tax.csv"

    status, _, err = cli(
        site,
        "report",
        "tax",
        "--facility",
        facility_id,
        *WINDOW,
        "--export",
        str(target),
    )

    assert status == 0, err
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "invoices,subtotal_cents,tax_cents,credited_tax_cents,net_tax_cents"
    assert lines[1].startswith("1,")


def test_the_group_figure_is_the_sum_of_the_sites(site: Path) -> None:
    """A group files one return, and its total is the sites' own figures added up."""

    facility_id, _invoice_id = taxed_site(site)

    status, out, err = cli(site, "--json", "report", "tax", "--all-sites", *WINDOW)

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["net_tax_cents"] == tax(site, facility_id)["net_tax_cents"]


def test_the_group_month_cut_names_a_site_and_a_month_on_every_row(site: Path) -> None:
    """A group filing monthly reads one row per site and month."""

    taxed_site(site)

    status, out, err = cli(site, "--json", "report", "tax", "--all-sites", "--by-month", *WINDOW)

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["site"] == "NORTH"
    assert rows[0]["month_start"].endswith("-01")
