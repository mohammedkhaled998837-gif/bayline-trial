"""What each carrier was billed at a site, and what it still owes.

`invoice list` prints the bills one by one, and the aging report ages them; neither says who the
site's billing is with. `invoice list --by-carrier` answers that, and these check it agrees with
the list it comes from and with the aging report's total.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli

AS_OF = "2026-12-31T00:00:00"


def rolled(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the billing roll-up."""

    return cli(
        site,
        "--json",
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--by-carrier",
        "--as-of",
        AS_OF,
        *arguments,
    )


def test_one_carrier_with_one_bill(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = rolled(site, facility_id)
    assert status == 0, err
    (row,) = json.loads(out)
    assert row["carrier_id"] == carrier_id
    assert row["invoice_count"] == 1
    assert row["billed_cents"] == 5000
    assert row["outstanding_cents"] == 5000
    assert row["settled_cents"] == 0


def test_a_void_bill_is_not_billed(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err

    status, out, err = rolled(site, facility_id)
    assert status == 0, err
    assert json.loads(out) == []


def test_the_rollup_totals_match_the_aging_report(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    _, out, _ = rolled(site, facility_id)
    rolled_total = sum(row["outstanding_cents"] for row in json.loads(out))
    _, aging, _ = cli(
        site, "--json", "report", "aging", "--facility", facility_id, "--as-of", AS_OF
    )
    assert rolled_total == sum(bucket["total_cents"] for bucket in json.loads(aging))


def test_a_second_carrier_with_nothing_billed_gets_no_row(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    add_carrier(site, code="OTHER")

    _, out, _ = rolled(site, facility_id)
    assert [row["carrier_id"] for row in json.loads(out)] == [carrier_id]


def test_the_page_and_the_file_carry_the_same_figures(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    page = tmp_path / "carriers.txt"
    target = tmp_path / "carriers.csv"

    status, _, err = cli(
        site,
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--by-carrier",
        "--as-of",
        AS_OF,
        "--out",
        str(page),
    )
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "BILLED PER CARRIER" in text
    assert "ACME" in text and "$50.00" in text

    status, _, err = cli(
        site,
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--by-carrier",
        "--as-of",
        AS_OF,
        "--export",
        str(target),
    )
    assert status == 0, err
    (row,) = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert int(row["billed_cents"]) == 5000
    assert int(row["settled_cents"]) == 0


def test_both_cuts_at_once_are_refused(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site, "invoice", "list", "--facility", facility_id, "--by-carrier", "--by-month"
    )
    assert status != 0
    assert "--by-carrier or --by-month" in err
