"""The late-money cuts as pages: what a collection meeting reads.

`report late --by-month --out` puts the month cut on paper. These run it through the real parser
and check the page carries the rate and the money the screen does.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def test_the_late_months_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    page = tmp_path / "late-months.txt"

    status, out, err = cli(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--rate-bps",
        "1800",
        "--by-month",
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "LATE MONEY BY MONTH" in written
    assert "18.0% a year" in written
    assert "$50.00" in written
    assert "wrote the late months" in out
