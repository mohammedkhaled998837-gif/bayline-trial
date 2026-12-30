"""What a site billed month by month, and what of it is still owed.

A single list of invoices answers today; a site wants to know whether it is billing steadily and
whether the money is coming in. `invoice list --by-month` answers both in one table, page or
file, and these check the months run oldest first, that a settled month still shows its billing,
and that the file agrees with the table.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli


def billed(site: Path, facility_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run the billing trend for one facility."""

    return cli(
        site,
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--by-month",
        "--as-of",
        "2027-01-31T00:00:00",
        *arguments,
    )


def test_the_months_run_from_the_oldest_to_the_newest(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--by-month",
        "--months",
        "3",
        "--as-of",
        "2027-01-31T00:00:00",
    )
    assert status == 0, err
    rows = json.loads(out)
    assert [row["month_start"] for row in rows] == ["2026-11-01", "2026-12-01", "2027-01-01"]
    assert sum(row["invoice_count"] for row in rows) == 1


def test_a_month_shows_its_billing_and_what_is_left(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)

    _, out, _ = billed(site, facility_id)
    december = [row for row in out.splitlines() if row.startswith("2026-12")]
    assert december, out
    line = december[0]
    assert "$50.00" in line
    assert "1" in line

    _, single, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    shown = json.loads(single)
    _, rolled, _ = cli(
        site,
        "--json",
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--by-month",
        "--as-of",
        "2027-01-31T00:00:00",
    )
    month = next(row for row in json.loads(rolled) if row["invoice_count"])
    assert month["billed_cents"] == shown["total_cents"]
    assert month["outstanding_cents"] == shown["outstanding_cents"]


def test_the_page_says_what_the_window_came_to(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "billed.txt"

    status, _, err = billed(site, facility_id, "--out", str(target))
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "BILLED, MONTH BY MONTH" in text
    assert "Billed in the window" in text
    assert "Still owed" in text


def test_the_file_carries_the_billing_and_the_settled_part(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "billed.csv"

    status, _, err = billed(site, facility_id, "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert len(rows) == 6
    assert set(rows[0]) == {
        "month_start",
        "invoice_count",
        "billed_cents",
        "outstanding_cents",
        "settled_cents",
    }
    for row in rows:
        assert int(row["settled_cents"]) == int(row["billed_cents"]) - int(row["outstanding_cents"])


def test_the_trend_still_honours_the_carrier_filter(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    other = add_carrier(site, code="OTHER")
    mine = tmp_path / "mine.csv"
    theirs = tmp_path / "theirs.csv"

    status, _, err = billed(site, facility_id, "--carrier", carrier_id, "--export", str(mine))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(mine.read_text(encoding="utf-8"))))
    assert sum(int(row["invoice_count"]) for row in rows) == 1

    status, _, err = billed(site, facility_id, "--carrier", other, "--export", str(theirs))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(theirs.read_text(encoding="utf-8"))))
    assert sum(int(row["invoice_count"]) for row in rows) == 0


def test_the_trend_honours_the_status_filter(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "paid.csv"

    status, _, err = billed(site, facility_id, "--status", "paid", "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert sum(int(row["invoice_count"]) for row in rows) == 0, "the bill is still issued"


def test_a_void_bill_is_not_counted_as_billed(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err
    target = tmp_path / "billed.csv"

    status, _, err = billed(site, facility_id, "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert sum(int(row["invoice_count"]) for row in rows) == 0
    assert sum(int(row["billed_cents"]) for row in rows) == 0
    assert sum(int(row["settled_cents"]) for row in rows) == 0


def test_a_paid_bill_still_counts_as_billed(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err
    target = tmp_path / "billed.csv"

    status, _, err = billed(site, facility_id, "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert sum(int(row["billed_cents"]) for row in rows) == 5000
    assert sum(int(row["outstanding_cents"]) for row in rows) == 0
