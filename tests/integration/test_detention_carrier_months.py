"""The detention cuts: one carrier's months, and the refusal that keeps them honest.

`report detention --by-carrier --by-month` answers who owes which month. These run it through
the real parser and check the cut against the month cut it came from.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def test_detention_can_be_read_per_carrier_per_month(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    start = str(invoice["period_start"])[:10]
    end = str(invoice["period_end"])[:10]

    status, out, err = cli(
        site,
        "--json",
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--by-carrier",
        "--by-month",
    )

    assert status == 0, err
    rows = payload(out)
    assert len(rows) == 1  # type: ignore[arg-type]
    assert rows[0]["carrier_id"] == carrier_id  # type: ignore[index]
    assert rows[0]["month_start"].endswith("-01")  # type: ignore[index]
    assert rows[0]["total_cents"] == 5000  # type: ignore[index]


def test_the_carrier_month_cut_adds_up_to_the_month_cut(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    span = (
        "--facility",
        facility_id,
        "--start",
        str(invoice["period_start"])[:10],
        "--end",
        str(invoice["period_end"])[:10],
    )

    by_carrier = payload(
        cli(site, "--json", "report", "detention", *span, "--by-carrier", "--by-month")[1]
    )
    by_month = payload(cli(site, "--json", "report", "detention", *span, "--by-month")[1])

    assert sum(row["total_cents"] for row in by_carrier) == sum(  # type: ignore[index]
        row["total_cents"]
        for row in by_month  # type: ignore[index]
    )


def test_the_carrier_month_cut_needs_its_month(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])

    status, _out, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        str(invoice["period_start"])[:10],
        "--end",
        str(invoice["period_end"])[:10],
        "--by-carrier",
    )

    assert status != 0
    assert "read with --by-month" in err
