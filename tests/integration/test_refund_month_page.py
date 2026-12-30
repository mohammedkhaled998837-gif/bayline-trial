"""The refund month page: what a site files with its books.

`report refunds --by-month --out` puts the month cut on paper, and only the month cut. These run
it through the real parser and check the refusal that keeps `--out` from writing the wrong page.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def test_the_refund_months_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "60.00"
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    status, _, err = cli(
        site,
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "10.00",
        "--reason",
        "overpaid",
        "--refunded-at",
        "2026-03-04T09:00:00",
    )
    assert status == 0, err
    page = tmp_path / "refund-months.txt"

    status, out, err = cli(
        site,
        "report",
        "refunds",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--by-month",
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "REFUNDS BY MONTH" in written
    assert "2026-03" in written
    assert "$10.00" in written
    assert "wrote the refund months" in out


def test_the_month_page_needs_the_month_cut(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _out, err = cli(
        site,
        "report",
        "refunds",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--by-week",
        "--out",
        str(tmp_path / "refunds.txt"),
    )

    assert status != 0
    assert "give --by-month with it" in err
