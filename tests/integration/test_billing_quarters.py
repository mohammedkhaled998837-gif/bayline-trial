"""`invoice list --by-quarter`: what a site billed, four closes a year.

The billing trend could only close on month ends, so a quarter figure was being picked out
of three rows by hand. The quarter cut groups the same invoices the month trend reads, on
the same void and draft rules, so a quarter is exactly the months inside it.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def billed_site(site: Path) -> str:
    """A facility with one issued invoice on the books."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)
    return facility_id


def listing(
    site: Path, facility_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run the invoice list as of the end of 2027."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--as-of",
        "2027-12-31T00:00:00",
        *arguments,
    )


def test_the_quarter_cut_closes_on_quarter_starts(site: Path) -> None:
    facility_id = billed_site(site)

    status, out, err = listing(site, facility_id, "--by-quarter", as_json=True)

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 4
    # The rows are the quarter starts, oldest first: October 2026 through the quarter
    # that closes on the as-of date.
    assert [row["quarter_start"][5:7] for row in rows] == ["01", "04", "07", "10"]
    for row in rows:
        assert row["quarter_start"][8:] == "01"


def test_the_quarters_hold_what_the_months_hold(site: Path) -> None:
    facility_id = billed_site(site)

    status, out, err = listing(site, facility_id, "--by-quarter", "--quarters", "6", as_json=True)
    assert status == 0, err
    quarters = json.loads(out)
    status, out, err = listing(site, facility_id, "--by-month", "--months", "18", as_json=True)
    assert status == 0, err
    months = json.loads(out)
    for field in ("invoice_count", "billed_cents", "outstanding_cents"):
        assert sum(row[field] for row in quarters) == sum(row[field] for row in months)


def test_the_quarter_cut_reads_as_a_table(site: Path) -> None:
    facility_id = billed_site(site)

    status, out, err = listing(site, facility_id, "--by-quarter")

    assert status == 0, err
    assert out.splitlines()[0].split() == [
        "QUARTER",
        "INVOICES",
        "BILLED",
        "STILL",
        "OWED",
        "SETTLED",
    ]


def test_the_quarter_cut_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id = billed_site(site)
    target = tmp_path / "billing-quarters.csv"

    status, _, err = listing(site, facility_id, "--by-quarter", "--export", str(target))

    assert status == 0, err
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("month_start,")
    assert len(lines) == 5


def test_a_carrier_can_be_read_by_quarter(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = listing(
        site, facility_id, "--by-quarter", "--carrier", carrier_id, as_json=True
    )

    assert status == 0, err
    assert len(json.loads(out)) == 4


def test_two_trend_cuts_at_once_are_refused(site: Path) -> None:
    facility_id = billed_site(site)

    status, _, err = listing(site, facility_id, "--by-quarter", "--by-month")

    assert status != 0
    assert "not both" in err
