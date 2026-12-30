"""`report promises`: the waiting the site did, added up for a period.

The figures have to come from the rows the invoice shows, so the test records a promise
through the command, ends it, and reads the report over a window that holds its day.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def _window() -> tuple[str, str]:
    today = date.today()
    return today.isoformat(), (today + timedelta(days=90)).isoformat()


def _promise(site: Path, invoice_id: str, *, amount: str = "20.00") -> str:
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        amount,
        "--for",
        (date.today() + timedelta(days=30)).isoformat(),
    )
    assert status == 0, err
    return str(json.loads(out)["id"])


def test_the_report_counts_the_promises_of_one_site(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    promise_id = _promise(site, invoice_id)
    cli(site, "invoice", "promise-keep", "--id", promise_id)
    start, end = _window()

    status, out, err = cli(
        site,
        "--json",
        "report",
        "promises",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
    )

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["promises"] == 1
    assert rows[0]["kept"] == 1
    assert rows[0]["promised_cents"] == 2000
    assert rows[0]["kept_cents"] == 2000


def test_a_window_that_holds_no_promise_says_so(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)
    _start, end = _window()

    status, out, err = cli(
        site,
        "report",
        "promises",
        "--facility",
        facility_id,
        "--start",
        (date.fromisoformat(end) + timedelta(days=1)).isoformat(),
        "--end",
        (date.fromisoformat(end) + timedelta(days=30)).isoformat(),
    )

    assert status == 0, err
    assert "no carrier promised anything" in out


def test_the_month_cut_holds_the_promised_day(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)
    start, end = _window()

    status, out, err = cli(
        site,
        "--json",
        "report",
        "promises",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--by-month",
    )

    assert status == 0, err
    months = json.loads(out)
    assert len(months) == 1
    assert months[0]["promises"] == 1
    assert months[0]["open"] == 1


def test_the_export_carries_the_rows_behind_the_figures(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)
    start, end = _window()
    target = tmp_path / "promises.csv"

    status, _out, err = cli(
        site,
        "report",
        "promises",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--export",
        str(target),
    )

    assert status == 0, err
    written = target.read_text()
    assert written.splitlines()[0] == "invoice_id,carrier_id,amount_cents,promised_for,state,note"
    assert len(written.splitlines()) == 2


def test_the_export_refuses_to_write_over_a_file(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)
    start, end = _window()
    target = tmp_path / "promises.csv"
    target.write_text("the operator's own file\n")

    status, _, err = cli(
        site,
        "report",
        "promises",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--export",
        str(target),
    )

    assert status == 2
    assert "already exists" in err


def test_the_group_report_holds_one_row_per_site(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)
    start, end = _window()

    status, out, err = cli(
        site, "--json", "report", "promises", "--all-sites", "--start", start, "--end", end
    )

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["promises"] == 1
    assert rows[0]["promised_cents"] == 2000


def test_the_past_due_list_names_the_promises_nobody_closed(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)

    status, out, err = cli(
        site, "--json", "report", "promises", "--facility", facility_id, "--past-due"
    )

    assert status == 0, err
    assert json.loads(out) == []

    status, out, err = cli(site, "report", "promises", "--facility", facility_id, "--past-due")

    assert status == 0, err
    assert "no promise is past its day" in out


def test_the_export_command_writes_the_promises_as_rows(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)
    start, end = _window()
    target = tmp_path / "promises-export.csv"

    status, _out, err = cli(
        site,
        "export",
        "promises",
        "--out",
        str(target),
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
    )

    assert status == 0, err
    lines = target.read_text().splitlines()
    assert lines[0] == "carrier_id,invoice_id,amount_cents,promised_for,state,note"
    assert len(lines) == 2
    assert ",2000," in lines[1]


def test_the_past_due_list_can_be_read_for_every_site(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)

    status, out, err = cli(site, "--json", "report", "promises", "--past-due", "--all-sites")

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["promises"] == 0


def test_the_past_due_list_says_which_site_it_needs(site: Path) -> None:
    status, _, err = cli(site, "report", "promises", "--past-due")

    assert status == 2
    assert "give --facility" in err


def test_the_report_says_how_late_a_carrier_pays_the_promises_it_keeps(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    promise_id = _promise(site, invoice_id)
    cli(site, "invoice", "promise-keep", "--id", promise_id)
    start, end = _window()

    status, out, err = cli(
        site,
        "--json",
        "report",
        "promises",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
    )

    assert status == 0, err
    rows = json.loads(out)
    assert rows[0]["kept_late_days"] is not None

    status, out, err = cli(
        site, "report", "promises", "--facility", facility_id, "--start", start, "--end", end
    )

    assert status == 0, err
    assert "LATE BY" in out


def test_the_past_due_list_can_be_exported(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "late.csv"

    status, _out, err = cli(
        site,
        "report",
        "promises",
        "--facility",
        facility_id,
        "--past-due",
        "--export",
        str(target),
    )

    assert status == 0, err
    assert target.read_text().splitlines()[0] == (
        "invoice_id,carrier_id,amount_cents,promised_for,days_past"
    )
