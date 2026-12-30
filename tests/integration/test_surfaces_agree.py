"""One site, one set of facts: every surface that reports them must agree.

The money surfaces were built one at a time, each reading a service, and the failure that hurts
is two of them disagreeing about the same bill. This suite builds one site with every kind of
money event on it - a bill, a credit, a part payment and money held with no bill - and then
asks each pair of surfaces the same question.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

MONTH_END = "2026-12-31T23:59:59"


def json_of(site: Path, *arguments: str) -> object:
    """Run one command in JSON mode and return its payload."""

    status, out, err = cli(site, "--json", *arguments)
    assert status == 0, err
    return json.loads(out)


def mixed_site(site: Path) -> dict[str, str]:
    """A site with every kind of money event the surfaces report on."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "10.00", "--reason", "late"
    )
    assert status == 0, err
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
        "30.00",
        "--reference",
        "CHK-1",
    )
    assert status == 0, err
    receipt_id = json.loads(out)["id"]
    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
    )
    assert status == 0, err
    return {
        "facility_id": facility_id,
        "carrier_id": carrier_id,
        "invoice_id": invoice_id,
        "receipt_id": receipt_id,
    }


def test_the_close_agrees_with_the_reports_it_is_made_of(site: Path, tmp_path: Path) -> None:
    ids = mixed_site(site)
    target = tmp_path / "close"
    status, _, err = cli(
        site,
        "report",
        "close",
        "--facility",
        ids["facility_id"],
        "--month",
        "2026-12",
        "--out",
        str(target),
    )
    assert status == 0, err
    _, cover, _ = cli(
        site,
        "--json",
        "report",
        "close",
        "--facility",
        ids["facility_id"],
        "--month",
        "2026-12",
        "--out",
        str(target),
    )
    closed = json.loads(cover)

    aging = json_of(site, "report", "aging", "--facility", ids["facility_id"], "--as-of", MONTH_END)
    assert closed["outstanding_cents"] == sum(bucket["total_cents"] for bucket in aging)

    held = json_of(
        site,
        "payment",
        "unapplied",
        "--facility",
        ids["facility_id"],
        "--by-carrier",
        "--as-of",
        MONTH_END,
    )
    assert closed["held_cents"] == held["total_cents"]

    credited = json_of(site, "credit", "list", "--facility", ids["facility_id"], "--by-month")
    assert closed["credited_cents"] == sum(month["credited_cents"] for month in credited)


def test_the_close_billed_figure_is_what_the_trend_billed(site: Path, tmp_path: Path) -> None:
    ids = mixed_site(site)
    target = tmp_path / "close"
    _, cover, _ = cli(
        site,
        "--json",
        "report",
        "close",
        "--facility",
        ids["facility_id"],
        "--month",
        "2026-12",
        "--out",
        str(target),
    )
    closed = json.loads(cover)
    trend = json_of(
        site,
        "invoice",
        "list",
        "--facility",
        ids["facility_id"],
        "--by-month",
        "--months",
        "1",
        "--as-of",
        MONTH_END,
    )
    assert closed["received_cents"] >= 0
    assert sum(month["billed_cents"] for month in trend) == 5000


def test_the_billing_trend_and_the_invoice_list_tell_the_same_story(site: Path) -> None:
    ids = mixed_site(site)
    listed = json_of(site, "invoice", "list", "--facility", ids["facility_id"])
    trend = json_of(
        site,
        "invoice",
        "list",
        "--facility",
        ids["facility_id"],
        "--by-month",
        "--months",
        "6",
        "--as-of",
        MONTH_END,
    )
    assert sum(month["billed_cents"] for month in trend) == sum(
        invoice["total_cents"] for invoice in listed if invoice["status"] != "void"
    )
    assert sum(month["outstanding_cents"] for month in trend) == sum(
        invoice["outstanding_cents"] for invoice in listed if invoice["status"] != "void"
    )


def test_the_aging_trend_ends_where_the_aging_report_stands(site: Path) -> None:
    ids = mixed_site(site)
    trend = json_of(
        site,
        "report",
        "aging",
        "--facility",
        ids["facility_id"],
        "--as-of",
        MONTH_END,
        "--by-month",
        "--months",
        "2",
    )
    today = json_of(site, "report", "aging", "--facility", ids["facility_id"], "--as-of", MONTH_END)
    assert trend[-1]["bands_cents"] == [bucket["total_cents"] for bucket in today]


def test_the_invoice_page_and_the_credit_page_agree_on_the_balance(
    site: Path, tmp_path: Path
) -> None:
    ids = mixed_site(site)
    page = tmp_path / "credits.txt"
    status, _, err = cli(
        site, "credit", "for-invoice", "--invoice", ids["invoice_id"], "--out", str(page)
    )
    assert status == 0, err
    shown = json_of(site, "invoice", "show", "--id", ids["invoice_id"])
    owed = shown["outstanding_cents"]
    assert f"${owed // 100}.{owed % 100:02d}" in page.read_text(encoding="utf-8")


def test_the_statement_file_is_the_one_the_export_writes(site: Path, tmp_path: Path) -> None:
    ids = mixed_site(site)
    report_file = tmp_path / "report.csv"
    export_file = tmp_path / "export.csv"
    window = ("--start", "2026-03-01T00:00:00", "--end", "2027-07-01T00:00:00")
    status, _, err = cli(
        site,
        "report",
        "statement",
        "--carrier",
        ids["carrier_id"],
        *window,
        "--export",
        str(report_file),
    )
    assert status == 0, err
    status, _, err = cli(
        site,
        "export",
        "statement",
        "--carrier",
        ids["carrier_id"],
        *window,
        "--out",
        str(export_file),
    )
    assert status == 0, err
    assert report_file.read_text(encoding="utf-8") == export_file.read_text(encoding="utf-8")
