"""`report cash --by-quarter`: a year of movement read four times, not twelve.

A board pack asks for quarters, and a quarter has to be the three months inside it rather
than a second sum that could drift. These read the same payments twice, once by month and
once by quarter, and check the quarter totals are exactly the months added up.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-01-01T00:00:00", "--end", "2027-01-01T00:00:00")


def receive(
    site: Path, facility_id: str, carrier_id: str, *, amount: str, at: str, ref: str
) -> None:
    """Take one cheque in through the CLI."""

    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        amount,
        "--reference",
        ref,
        "--received-at",
        at,
    )
    assert status == 0, err


def two_quarters(site: Path) -> tuple[str, str]:
    """A site with a March cheque and a July cheque, one in each of two quarters."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
    receive(
        site,
        facility_id,
        carrier_id,
        amount="40.00",
        at="2026-03-05T10:00:00",
        ref="CHQ-Q1",
    )
    receive(
        site,
        facility_id,
        carrier_id,
        amount="25.00",
        at="2026-07-09T10:00:00",
        ref="CHQ-Q3",
    )
    return facility_id, carrier_id


def cash(
    site: Path, facility_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run the cash report over the year under test."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "cash",
        "--facility",
        facility_id,
        *WINDOW,
        *arguments,
    )


def test_the_quarter_cut_names_the_first_day_of_the_quarter(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = cash(site, facility_id, "--by-quarter", as_json=True)

    assert status == 0, err
    quarters = json.loads(out)
    assert [row["quarter_start"] for row in quarters] == ["2026-01-01", "2026-07-01"]
    assert [row["receipts_cents"] for row in quarters] == [4000, 2500]
    assert [row["net_cents"] for row in quarters] == [4000, 2500]


def test_the_quarters_are_the_months_added_up(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = cash(site, facility_id, "--by-quarter", as_json=True)
    assert status == 0, err
    quarters = json.loads(out)
    status, out, err = cash(site, facility_id, "--by-month", as_json=True)
    assert status == 0, err
    months = json.loads(out)
    for field in ("receipts_cents", "refunds_cents", "net_cents", "held_cents"):
        assert sum(row[field] for row in quarters) == sum(row[field] for row in months)


def test_the_quarter_cut_reads_as_a_table(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = cash(site, facility_id, "--by-quarter")

    assert status == 0, err
    assert out.splitlines()[0].split() == ["QUARTER", "IN", "OUT", "NET", "HELD"]
    assert "2026-01" in out
    assert "2026-07" in out
    assert "net for the period $65.00" in out


def test_one_carrier_can_be_read_by_quarter(site: Path) -> None:
    facility_id, carrier_id = two_quarters(site)

    status, out, err = cash(
        site, facility_id, "--by-quarter", "--carrier", carrier_id, as_json=True
    )

    assert status == 0, err
    assert len(json.loads(out)) == 2


def test_only_money_in_can_be_read_by_quarter(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, out, err = cash(site, facility_id, "--by-quarter", "--kind", "refund", as_json=True)

    assert status == 0, err
    assert json.loads(out) == []


def test_two_cuts_at_once_are_refused_by_name(site: Path) -> None:
    facility_id, _carrier_id = two_quarters(site)

    status, _, err = cash(site, facility_id, "--by-month", "--by-quarter")

    assert status != 0
    assert "--by-quarter" in err
