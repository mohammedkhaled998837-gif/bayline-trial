"""Refunds cut by quarter: money sent back, read four times a year.

`report refunds --by-quarter` groups the refunds the period report reads by the calendar
quarter the money left in. These check a quarter is the months inside it, that the cut is
refused beside another cut, and that the table names the quarter it is talking about.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-01-01T00:00:00", "--end", "2027-01-01T00:00:00")


def two_quarters(site: Path) -> tuple[str, str]:
    """A site that sent money back in February and again in August."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    for amount, when in (("10.00", "2026-02-10T10:00:00"), ("15.00", "2026-08-11T10:00:00")):
        status, out, err = cli(
            site,
            "--json",
            "payment",
            "receive",
            "--invoice",
            invoice_id,
            "--amount",
            amount,
            "--received-at",
            when,
        )
        assert status == 0, err
        receipt_id = json.loads(out)["id"]
        status, _, err = cli(
            site,
            "refund",
            "create",
            "--payment",
            receipt_id,
            "--amount",
            amount,
            "--reason",
            "back",
            "--refunded-at",
            when,
        )
        assert status == 0, err
    return facility_id, carrier_id


def refunds(
    site: Path, facility_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run the refunds report over the year under test."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "refunds",
        "--facility",
        facility_id,
        *WINDOW,
        *arguments,
    )


def test_the_quarter_cut_names_the_first_day_of_the_quarter(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = refunds(site, facility_id, "--by-quarter", as_json=True)

    assert status == 0, err
    quarters = json.loads(out)
    assert [row["quarter_start"] for row in quarters] == ["2026-01-01", "2026-07-01"]
    assert [row["total_cents"] for row in quarters] == [1000, 1500]
    assert [row["refunds"] for row in quarters] == [1, 1]


def test_the_quarters_are_the_months_added_up(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = refunds(site, facility_id, "--by-quarter", as_json=True)
    assert status == 0, err
    quarters = json.loads(out)
    status, out, err = refunds(site, facility_id, "--by-month", as_json=True)
    assert status == 0, err
    months = json.loads(out)
    for field in ("refunds", "total_cents", "on_account_cents"):
        assert sum(row[field] for row in quarters) == sum(row[field] for row in months)


def test_the_quarter_cut_reads_as_a_table(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = refunds(site, facility_id, "--by-quarter")

    assert status == 0, err
    assert out.splitlines()[0].split() == ["QUARTER", "REFUNDS", "TOTAL", "FROM", "ACCOUNT"]
    assert "2026-01-01" in out
    assert "sent back in the period $25.00" in out


def test_one_carrier_can_be_read_by_quarter(site: Path) -> None:
    facility_id, carrier_id = two_quarters(site)

    status, out, err = refunds(
        site, facility_id, "--by-quarter", "--carrier", carrier_id, as_json=True
    )

    assert status == 0, err
    assert len(json.loads(out)) == 2


def test_the_quarter_cut_refuses_the_page_it_cannot_write(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)
    target = tmp_path / "refunds.txt"

    status, _, err = refunds(site, facility_id, "--by-quarter", "--out", str(target))

    assert status != 0
    assert "--by-month" in err
    assert not target.exists()


def test_three_cuts_at_once_are_refused(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, _, err = refunds(site, facility_id, "--by-quarter", "--by-week")

    assert status != 0
    assert "not both" in err
