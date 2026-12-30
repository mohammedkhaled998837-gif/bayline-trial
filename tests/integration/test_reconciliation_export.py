"""The reconciliation as the file a bookkeeper checks the bank statement against.

`report reconciliation` and `report facility-reconciliation` printed a table and a page, and
the accountant kept retyping the figures into a sheet. These run `--export` over the per-carrier
rows and the weekly cut and check the file says what the table says, week by week, including
the weeks where nothing moved.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2027-07-01T00:00:00")


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries, so a test can name a column."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def paid_site(site: Path) -> tuple[str, str]:
    """A site with a bill and money against it, so the cash figures are not all zero."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "20.00",
        "--reference",
        "CHK-1",
        "--received-at",
        "2026-03-05T09:00:00",
    )
    assert status == 0, err
    payment_id = json.loads(out)["id"]
    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
    )
    assert status == 0, err
    return facility_id, carrier_id


def test_the_per_carrier_rows_come_out_with_their_net_and_held(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = paid_site(site)
    target = tmp_path / "carriers.csv"

    status, _, err = cli(
        site,
        "report",
        "reconciliation",
        "--facility",
        facility_id,
        *WINDOW,
        "--export",
        str(target),
    )
    assert status == 0, err

    (row,) = rows_of(target)
    assert row["carrier_id"] == carrier_id
    assert int(row["receipts_cents"]) == 2000
    assert int(row["net_cents"]) == int(row["receipts_cents"]) - int(row["refunds_cents"])

    _, out, _ = cli(site, "--json", "report", "reconciliation", "--facility", facility_id, *WINDOW)
    (payload,) = json.loads(out)
    assert int(row["receipts_cents"]) == payload["receipts_cents"]
    assert int(row["held_cents"]) == payload["held_cents"]


def test_the_weekly_cut_adds_up_to_the_same_cash(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id = paid_site(site)
    target = tmp_path / "weeks.csv"

    status, _, err = cli(
        site,
        "report",
        "facility-reconciliation",
        "--facility",
        facility_id,
        *WINDOW,
        "--by-week",
        "--export",
        str(target),
    )
    assert status == 0, err

    rows = rows_of(target)
    assert rows, "the week the money landed is on the file"
    for row in rows:
        assert int(row["net_cents"]) == int(row["receipts_cents"]) - int(row["refunds_cents"])
    assert sum(int(row["receipts_cents"]) for row in rows) == 2000
    assert [row["week_start"] for row in rows] == sorted(row["week_start"] for row in rows)


def test_the_carrier_rows_come_out_from_the_site_report_too(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = paid_site(site)
    target = tmp_path / "site.csv"

    status, _, err = cli(
        site,
        "report",
        "facility-reconciliation",
        "--facility",
        facility_id,
        *WINDOW,
        "--export",
        str(target),
    )
    assert status == 0, err

    (row,) = rows_of(target)
    assert row["carrier_id"] == carrier_id
    assert int(row["receipts_cents"]) == 2000


def test_a_site_with_no_cash_writes_a_header_and_no_rows(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id = paid_site(site)
    target = tmp_path / "quiet.csv"

    status, _, err = cli(
        site,
        "report",
        "reconciliation",
        "--facility",
        facility_id,
        "--start",
        "2020-01-01T00:00:00",
        "--end",
        "2020-02-01T00:00:00",
        "--export",
        str(target),
    )
    assert status == 0, err
    assert target.read_text(encoding="utf-8").splitlines() == [
        "carrier_id,receipts_cents,refunds_cents,net_cents,held_cents"
    ]
