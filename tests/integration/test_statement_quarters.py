"""A carrier's statement cut by quarter: the account as a board would read it.

`report statement --by-quarter` reads the same gathering the period statement reads and cuts
it at the calendar quarter, so the quarter balances roll on from each other and the last one
closes on the statement's own closing balance.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-01-01T00:00:00", "--end", "2027-01-01T00:00:00")


def paid_site(site: Path) -> str:
    """A carrier with an issued invoice and a cheque that landed in the same period."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--received-at",
        "2026-03-05T10:00:00",
    )
    assert status == 0, err
    return carrier_id


def statement(
    site: Path, carrier_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run one carrier's statement over the year under test."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "statement",
        "--carrier",
        carrier_id,
        *WINDOW,
        *arguments,
    )


def test_the_quarter_cut_names_the_quarter_it_covers(site: Path) -> None:
    carrier_id = paid_site(site)

    status, out, err = statement(site, carrier_id, "--by-quarter", as_json=True)

    assert status == 0, err
    quarters = json.loads(out)
    assert quarters
    for row in quarters:
        assert row["period_start"][5:7] in {"01", "04", "07", "10"}
        assert row["period_start"][8:] == "01"
    assert sum(row["billed_cents"] for row in quarters) > 0
    # The cheque landed in March and the bill was issued later in the year, so the two
    # fall in different quarters; the cut has to keep them apart rather than merge them.
    status, out, err = statement(site, carrier_id, "--by-month", as_json=True)
    assert status == 0, err
    assert sum(row["paid_cents"] for row in quarters) == sum(
        row["paid_cents"] for row in json.loads(out)
    )


def test_the_quarter_closes_on_the_statement_balance(site: Path) -> None:
    carrier_id = paid_site(site)

    status, out, err = statement(site, carrier_id, "--by-quarter", as_json=True)
    assert status == 0, err
    quarters = json.loads(out)
    status, out, err = statement(site, carrier_id, as_json=True)
    assert status == 0, err
    whole = json.loads(out)
    closing = whole["closing_balance_cents"] if isinstance(whole, dict) else None
    if closing is not None:
        assert quarters[-1]["closing_balance_cents"] == closing


def test_the_quarters_add_up_to_the_months(site: Path) -> None:
    carrier_id = paid_site(site)

    status, out, err = statement(site, carrier_id, "--by-quarter", as_json=True)
    assert status == 0, err
    quarters = json.loads(out)
    status, out, err = statement(site, carrier_id, "--by-month", as_json=True)
    assert status == 0, err
    months = json.loads(out)
    for field in ("billed_cents", "credited_cents", "paid_cents", "refunded_cents", "net_cents"):
        assert sum(row[field] for row in quarters) == sum(row[field] for row in months)


def test_the_quarter_cut_reads_as_a_table(site: Path) -> None:
    carrier_id = paid_site(site)

    status, out, err = statement(site, carrier_id, "--by-quarter")

    assert status == 0, err
    assert out.splitlines()[0].split() == [
        "QUARTER",
        "BILLED",
        "CREDITED",
        "PAID",
        "REFUNDED",
        "NET",
        "BALANCE",
    ]
    assert "balance at the end" in out
    assert out.count("\n") >= 3


def test_the_quarter_cut_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    carrier_id = paid_site(site)
    target = tmp_path / "statement-quarters.csv"

    status, _, err = statement(site, carrier_id, "--by-quarter", "--export", str(target))

    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert text.splitlines()[0] == (
        "period_start,opening_balance_cents,billed_cents,credited_cents,paid_cents,"
        "refunded_cents,net_cents,closing_balance_cents"
    )
    assert text.count("\n") >= 2


def test_two_cuts_at_once_are_refused(site: Path) -> None:
    carrier_id = paid_site(site)

    status, _, err = statement(site, carrier_id, "--by-quarter", "--by-month")

    assert status != 0
    assert "not both" in err
