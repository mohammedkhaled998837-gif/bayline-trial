"""The due list: what falls due next, on screen, on a page and in a spreadsheet.

`report late` looks at what should already have been paid; these run the other
direction through the real parser, so a carrier can be called before the date instead
of after it.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def due_moment(site: Path, invoice_id: str, *, days: int) -> str:
    """The instant a few days before an invoice falls due, as the CLI wants it."""

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    due_at = datetime.fromisoformat(str(invoice["due_at"]).replace("Z", "+00:00"))
    return (due_at - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")


def test_the_due_list_shows_an_invoice_before_its_date(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "7",
    )
    assert status == 0, err
    rows = payload(out)
    assert len(rows) == 1  # type: ignore[arg-type]
    assert rows[0]["days_until"] == 5  # type: ignore[index]
    assert rows[0]["outstanding_cents"] == 5000  # type: ignore[index]

    status, out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "3",
    )
    assert status == 0, err
    assert "nothing falls due in the next 3 days" in out


def test_the_due_page_is_a_calling_sheet(site: Path, tmp_path: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    target = tmp_path / "due.txt"

    status, out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=2),
        "--within",
        "7",
        "--out",
        str(target),
    )
    assert status == 0, err
    page = target.read_text(encoding="utf-8")
    assert "DUE SHORTLY" in page
    assert "NORTH-2026-00001" in page
    assert "$50.00" in page
    assert "wrote the due list" in out


def test_the_due_list_drops_an_invoice_money_already_covered(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id)
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "7",
    )
    assert status == 0, err
    assert payload(out) == []


def test_the_due_list_exports_the_same_rows_it_prints(site: Path, tmp_path: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    as_of = due_moment(site, invoice_id, days=5)
    target = tmp_path / "due.csv"

    status, _out, err = cli(
        site,
        "export",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--within",
        "7",
        "--out",
        str(target),
    )
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "carrier_id,invoice_id,number,due_at,days_until,outstanding_cents"
    assert len(rows) == 2
    assert "NORTH-2026-00001" in rows[1]
    assert ",5,5000" in rows[1]


def test_the_invoice_list_can_be_asked_which_are_due_by_a_day(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    due_day = due_moment(site, invoice_id, days=0)[:10]
    early = due_moment(site, invoice_id, days=1)[:10]

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--due-before",
        due_day,
    )
    assert status == 0, err
    assert [row["id"] for row in payload(out)] == [invoice_id]  # type: ignore[index]

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--due-before",
        early,
    )
    assert status == 0, err
    assert payload(out) == []


def test_the_due_list_can_be_rolled_up_per_carrier(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "7",
        "--by-carrier",
    )
    assert status == 0, err
    rolled = payload(out)
    assert rolled == [  # type: ignore[index]
        {
            "carrier_id": carrier_id,
            "invoices": 1,
            "total_cents": 5000,
            "soonest_days_until": 5,
        }
    ]

    status, out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "7",
        "--by-carrier",
    )
    assert status == 0, err
    assert "due in the window $50.00" in out


def test_the_due_list_can_be_read_as_a_forecast(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "90",
        "--by-month",
    )

    assert status == 0, err
    months = payload(out)
    assert len(months) == 1  # type: ignore[arg-type]
    assert months[0]["invoices"] == 1  # type: ignore[index]
    assert months[0]["due_cents"] == 5000  # type: ignore[index]
    assert months[0]["month_start"].endswith("-01")  # type: ignore[index]


def test_the_forecast_prints_a_table(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "90",
        "--by-month",
    )

    assert status == 0, err
    assert "MONTH" in out
    assert "forecast in the window $50.00" in out


def test_the_two_due_roll_ups_are_not_asked_for_at_once(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    status, _out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--by-carrier",
        "--by-month",
    )

    assert status != 0
    assert "not both" in err


def test_the_forecast_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    page = tmp_path / "forecast.txt"

    status, out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "90",
        "--by-month",
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "MONEY FALLING DUE" in written
    assert "the next 90 days" in written
    assert "$50.00" in written
    assert "wrote the due forecast" in out


def test_the_calling_sheet_is_written_per_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    page = tmp_path / "calls.txt"

    status, out, err = cli(
        site,
        "report",
        "due",
        "--facility",
        facility_id,
        "--as-of",
        due_moment(site, invoice_id, days=5),
        "--within",
        "7",
        "--by-carrier",
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "DUE BY CARRIER" in written
    assert "ACME" in written
    assert "first in 5d" in written
    assert "$50.00" in written
    assert "wrote the due calling sheet" in out
