"""The statement as a file the carrier's accountant can load.

`report statement` printed a table, and `export statement` wrote the movements as CSV, but the
weekly and monthly cuts had no file at all. These run `report statement --export` over the
three cuts and check the file says what the table says, including the opening balance of a
period being the closing balance of the one before it.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("--start", "2026-03-01T00:00:00", "--end", "2027-07-01T00:00:00")


def statement(site: Path, carrier_id: str, *arguments: str) -> tuple[int, str, str]:
    """Run `report statement` with the standard window and whatever cut was asked for."""

    return cli(site, "report", "statement", "--carrier", carrier_id, *WINDOW, *arguments)


def rows_of(target: Path) -> list[dict[str, str]]:
    """The CSV rows as dictionaries, so a test can name a column."""

    return list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))


def test_the_movements_come_out_as_the_file_export_statement_writes(
    site: Path, tmp_path: Path
) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    report_file = tmp_path / "report.csv"
    export_file = tmp_path / "export.csv"

    status, _, err = statement(site, carrier_id, "--export", str(report_file))
    assert status == 0, err
    status, _, err = cli(
        site, "export", "statement", "--carrier", carrier_id, *WINDOW, "--out", str(export_file)
    )
    assert status == 0, err

    assert report_file.read_text(encoding="utf-8") == export_file.read_text(encoding="utf-8")
    first = rows_of(report_file)[0]
    assert first["kind"] == "invoice"
    assert int(first["balance_cents"]) > 0


def test_the_weekly_cut_comes_out_with_its_balances(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "weeks.csv"

    status, _, err = statement(site, carrier_id, "--by-week", "--export", str(target))
    assert status == 0, err
    _, out, _ = cli(
        site, "--json", "report", "statement", "--carrier", carrier_id, *WINDOW, "--by-week"
    )
    payloads = json.loads(out)
    rows = rows_of(target)
    assert len(rows) == len(payloads)
    for row, payload in zip(rows, payloads, strict=True):
        assert payload["period_start"].startswith(row["period_start"])
        assert int(row["billed_cents"]) == payload["billed_cents"]
        assert int(row["closing_balance_cents"]) == payload["closing_balance_cents"]
    assert int(rows[0]["opening_balance_cents"]) == 0
    assert int(rows[-1]["closing_balance_cents"]) > 0


def test_the_monthly_cut_carries_the_balance_across_the_gap(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "months.csv"

    status, _, err = statement(site, carrier_id, "--by-month", "--export", str(target))
    assert status == 0, err
    rows = rows_of(target)
    assert rows, "the month the bill was raised is on the file"
    assert int(rows[0]["opening_balance_cents"]) == 0
    assert rows[-1]["closing_balance_cents"] == rows[-1]["billed_cents"]
    _, out, _ = cli(
        site, "--json", "report", "statement", "--carrier", carrier_id, *WINDOW, "--by-month"
    )
    months = json.loads(out)
    assert [row["period_start"] for row in rows] == [month["period_start"][:10] for month in months]
    assert int(rows[-1]["closing_balance_cents"]) == months[-1]["closing_balance_cents"]


def test_an_untouched_account_writes_a_header_and_no_rows(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "empty.csv"

    status, _, err = cli(
        site,
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2020-01-01T00:00:00",
        "--end",
        "2020-03-01T00:00:00",
        "--by-month",
        "--export",
        str(target),
    )
    assert status == 0, err
    assert target.read_text(encoding="utf-8").splitlines()[0].startswith("period_start")
    assert rows_of(target) == []
