"""Every money surface, asked the same question after the same history.

Each screen reads `services.billing.outstanding_for`, so they agree by construction. What
that cannot catch is a surface that reads a different set of invoices: one that counts a
void, one that reads the invoice total instead of what is left, one that sums the wrong
rows. This walks a site through a credit, a payment and a refund, and then through a void,
and holds every surface to one number.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload

AS_OF = "2027-06-01T00:00:00"
YEAR = ("--start", "2026-01-01T00:00:00", "--end", "2027-12-31T00:00:00")


def answer(site: Path, *arguments: str) -> object:
    """Run one command as JSON and return its payload."""

    status, out, err = cli(site, "--json", *arguments)
    assert status == 0, err
    return payload(out)


def later_invoice(site: Path, facility_id: str, carrier_id: str) -> str:
    """A second invoice for the same carrier, for a stay that has not happened yet."""

    door_id = answer(site, "door", "list", "--facility", facility_id)[0]["id"]  # type: ignore[index]
    status, out, err = cli(
        site,
        "--json",
        "appointment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--door",
        door_id,
        "--kind",
        "live",
        "--start",
        "2027-02-08T10:00:00",
        "--end",
        "2027-02-08T11:00:00",
    )
    assert status == 0, err
    appointment_id = json.loads(out)["id"]
    for step in ("confirmed", "checked_in"):
        cli(site, "appointment", "advance", "--id", appointment_id, "--status", step)
    for kind, at in (
        ("arrival", "2027-02-08T10:00:00"),
        ("departure", "2027-02-10T12:00:00"),
    ):
        status, _, err = cli(
            site,
            "gate",
            "record",
            "--facility",
            facility_id,
            "--carrier",
            carrier_id,
            "--trailer",
            "TRL-9",
            "--kind",
            kind,
            "--at",
            at,
            "--appointment",
            appointment_id,
        )
        assert status == 0, err
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2027-02-01T00:00:00",
        "--end",
        "2027-03-01T00:00:00",
    )
    assert status == 0, err
    invoice_id = json.loads(out)["id"]
    status, _, err = cli(site, "invoice", "issue", "--id", invoice_id)
    assert status == 0, err
    return invoice_id


def check_surfaces_agree(owed: dict[str, int], expected: int) -> None:
    """Hold every surface to one number, and the due/late split to the same total.

    ``report due`` only carries bills that have not fallen due yet and ``report late`` the
    ones that have, so neither alone is the outstanding figure; together they are, which is
    the invariant worth holding them to.
    """

    assert owed["late"] + owed["due"] == expected, owed
    for surface in ("aging", "aging_by_carrier", "digest", "portfolio", "statement"):
        assert owed[surface] == expected, (surface, owed)


def outstanding_everywhere(site: Path, facility_id: str, carrier_id: str) -> dict[str, int]:
    """Ask every money surface what is still owed, in one place."""

    aging = answer(site, "report", "aging", "--facility", facility_id, "--as-of", AS_OF)
    per_carrier = answer(
        site, "report", "aging", "--facility", facility_id, "--as-of", AS_OF, "--by-carrier"
    )
    late = answer(site, "report", "late", "--facility", facility_id, "--as-of", AS_OF)
    due = answer(
        site, "report", "due", "--facility", facility_id, "--as-of", AS_OF, "--within", "400"
    )
    digest = answer(site, "report", "digest", "--as-of", AS_OF)
    portfolio = answer(site, "report", "portfolio", "--as-of", AS_OF)
    statement = answer(site, "report", "statement", "--carrier", carrier_id, *YEAR)
    return {
        "aging": sum(bucket["total_cents"] for bucket in aging),  # type: ignore[index]
        "aging_by_carrier": sum(row["total_cents"] for row in per_carrier),  # type: ignore[index]
        "late": sum(row["outstanding_cents"] for row in late),  # type: ignore[index]
        "due": sum(row["outstanding_cents"] for row in due),  # type: ignore[index]
        "digest": digest["outstanding_cents"],  # type: ignore[index]
        "portfolio": sum(row["outstanding_cents"] for row in portfolio),  # type: ignore[index]
        "statement": statement["closing_balance_cents"],  # type: ignore[index]
    }


def test_every_surface_agrees_after_a_credit_a_payment_and_a_refund(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    later_invoice(site, facility_id, carrier_id)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "45.00"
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
        "45.00",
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
        "10.00",
    )
    assert status == 0, err
    overpaid = json.loads(out)["id"]
    status, _, err = cli(
        site, "refund", "create", "--payment", overpaid, "--amount", "10.00", "--reason", "overpaid"
    )
    assert status == 0, err

    owed = outstanding_everywhere(site, facility_id, carrier_id)
    later = answer(site, "invoice", "list", "--facility", facility_id, "--status", "issued")
    later_total = sum(invoice["outstanding_cents"] for invoice in later)  # type: ignore[index]

    check_surfaces_agree(owed, later_total)
    assert later_total > 0
    assert answer(site, "invoice", "show", "--id", invoice_id)["outstanding_cents"] == 0  # type: ignore[index]
    assert answer(site, "report", "held", "--as-of", AS_OF) == []
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_every_surface_drops_an_invoice_that_was_taken_back(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    doomed = later_invoice(site, facility_id, carrier_id)

    before = outstanding_everywhere(site, facility_id, carrier_id)
    status, _, err = cli(site, "invoice", "void", "--id", doomed)
    assert status == 0, err
    after = outstanding_everywhere(site, facility_id, carrier_id)

    check_surfaces_agree(before, before["aging"])
    check_surfaces_agree(after, 5000)
    assert before["aging"] > after["aging"]
    assert answer(site, "invoice", "show", "--id", invoice_id)["outstanding_cents"] == 5000  # type: ignore[index]
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_a_void_can_be_looked_at_before_it_is_done(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "60.00"
    )
    assert status == 0, err
    receipt_id = json.loads(out)["id"]

    preview = answer(site, "invoice", "void", "--id", invoice_id, "--dry-run")

    assert preview["dry_run"] is True  # type: ignore[index]
    assert preview["blocked"] is False  # type: ignore[index]
    assert preview["credit_notes"] == 1  # type: ignore[index]
    assert preview["credited_cents"] == 500  # type: ignore[index]
    assert preview["receipts_to_detach"] == [receipt_id]  # type: ignore[index]
    assert preview["applied_cents"] == 0  # type: ignore[index]
    assert answer(site, "invoice", "show", "--id", invoice_id)["status"] == "issued"  # type: ignore[index]
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_a_void_that_would_be_refused_says_so_in_the_preview(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00")
    assert status == 0, err

    preview = answer(site, "invoice", "void", "--id", invoice_id, "--dry-run")

    assert preview["blocked"] is True  # type: ignore[index]
    assert preview["applied_cents"] == 1000  # type: ignore[index]
    assert answer(site, "invoice", "show", "--id", invoice_id)["status"] == "issued"  # type: ignore[index]


def test_a_reversal_can_be_looked_at_before_it_is_done(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "late",
    )
    assert status == 0, err
    note_id = json.loads(out)["id"]
    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    owing = json.loads(out)["outstanding_cents"]
    status, _out, err = cli(
        site, "--json", "invoice", "pay", "--id", invoice_id, "--amount", f"{owing / 100:.2f}"
    )
    assert status == 0, err

    preview = answer(
        site, "credit", "reverse", "--id", note_id, "--reason", "raised in error", "--dry-run"
    )

    assert preview["dry_run"] is True  # type: ignore[index]
    assert preview["reopens"] is True  # type: ignore[index]
    assert preview["owed_after_cents"] == 500  # type: ignore[index]
    assert answer(site, "invoice", "show", "--id", invoice_id)["status"] == "paid"  # type: ignore[index]
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_the_reversal_preview_matches_the_reversal(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "late",
    )
    assert status == 0, err
    note_id = json.loads(out)["id"]
    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    owing = json.loads(out)["outstanding_cents"]
    status, _out, err = cli(
        site, "--json", "invoice", "pay", "--id", invoice_id, "--amount", f"{owing / 100:.2f}"
    )
    assert status == 0, err
    preview = answer(
        site, "credit", "reverse", "--id", note_id, "--reason", "raised in error", "--dry-run"
    )

    status, _out, err = cli(
        site, "credit", "reverse", "--id", note_id, "--reason", "raised in error"
    )

    assert status == 0, err
    shown = answer(site, "invoice", "show", "--id", invoice_id)
    assert shown["status"] == "issued"  # type: ignore[index]
    assert shown["outstanding_cents"] == preview["owed_after_cents"]  # type: ignore[index]


def test_a_reversal_preview_that_would_be_refused_says_so(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "late",
    )
    assert status == 0, err
    note_id = json.loads(out)["id"]
    cli(site, "credit", "reverse", "--id", note_id, "--reason", "mistake")

    status, _out, err = cli(
        site, "credit", "reverse", "--id", note_id, "--reason", "again", "--dry-run"
    )

    assert status != 0
    assert "already reversed" in err


def test_a_statement_can_be_read_month_by_month(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    months = answer(
        site,
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2027-12-31T00:00:00",
        "--by-month",
    )

    assert isinstance(months, list)
    assert len(months) == 1
    assert months[0]["period_start"].endswith("-01")  # type: ignore[index]
    assert months[0]["billed_cents"] == 5000  # type: ignore[index]
    assert months[0]["closing_balance_cents"] == 5000  # type: ignore[index]


def test_the_monthly_statement_and_the_weekly_one_end_on_one_balance(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    span = (
        "--carrier",
        carrier_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2027-12-31T00:00:00",
    )
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00")
    assert status == 0, err

    weeks = answer(site, "report", "statement", *span, "--by-week")
    months = answer(site, "report", "statement", *span, "--by-month")

    assert sum(row["net_cents"] for row in weeks) == sum(  # type: ignore[index]
        row["net_cents"]
        for row in months  # type: ignore[index]
    )
    assert weeks[-1]["closing_balance_cents"] == months[-1]["closing_balance_cents"]  # type: ignore[index]
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_credit_notes_can_be_read_month_by_month(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err

    months = answer(site, "credit", "list", "--facility", _facility_id, "--by-month")

    assert isinstance(months, list)
    assert len(months) == 1
    assert months[0]["notes"] == 1  # type: ignore[index]
    assert months[0]["credited_cents"] == 500  # type: ignore[index]
    assert months[0]["net_cents"] == 500  # type: ignore[index]


def test_the_credit_roll_ups_export_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err
    months = tmp_path / "credits-by-month.csv"
    carriers = tmp_path / "credits-by-carrier.csv"

    status, out, err = cli(
        site, "credit", "list", "--facility", facility_id, "--by-month", "--export", str(months)
    )
    assert status == 0, err
    assert "wrote the credit roll-up" in out
    month_rows = months.read_text(encoding="utf-8").splitlines()
    assert month_rows[0] == (
        "month_start,notes,credited_cents,tax_cents,net_cents,reversed_notes,reversed_cents"
    )
    assert month_rows[1].endswith(",500,0,500,0,0")

    status, _out, err = cli(
        site, "credit", "list", "--facility", facility_id, "--by-carrier", "--export", str(carriers)
    )
    assert status == 0, err
    carrier_rows = carriers.read_text(encoding="utf-8").splitlines()
    assert carrier_rows[0] == (
        "carrier_name,notes,credited_cents,tax_cents,net_cents,reversed_notes,reversed_cents"
    )
    assert carrier_rows[1].startswith("ACME,1,500,0,500,0,0")


def test_the_portfolio_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    billable_site(site)
    page = tmp_path / "portfolio.txt"

    status, out, err = cli(
        site, "report", "portfolio", "--as-of", "2026-03-10T00:00:00", "--out", str(page)
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "PORTFOLIO" in written
    assert "NORTH" in written
    assert "Total outstanding" in written
    assert "wrote the portfolio page" in out


def test_the_portfolio_page_and_the_export_agree(site: Path, tmp_path: Path) -> None:
    billable_site(site)
    page = tmp_path / "portfolio.txt"
    rows = tmp_path / "portfolio.csv"

    status, _out, err = cli(
        site, "report", "portfolio", "--as-of", "2026-03-10T00:00:00", "--out", str(page)
    )
    assert status == 0, err
    status, _out, err = cli(
        site, "report", "portfolio", "--as-of", "2026-03-10T00:00:00", "--export", str(rows)
    )
    assert status == 0, err

    table_rows = answer(site, "report", "portfolio", "--as-of", "2026-03-10T00:00:00")
    csv_rows = rows.read_text(encoding="utf-8").splitlines()
    assert csv_rows[0].startswith("site_code,site_name,open_invoices")
    assert len(csv_rows) == len(table_rows) + 1  # type: ignore[arg-type]
    assert f",{table_rows[0]['outstanding_cents']}," in csv_rows[1]  # type: ignore[index]
    assert f"{table_rows[0]['outstanding_cents'] / 100:.2f}" in page.read_text(encoding="utf-8")  # type: ignore[index]


def test_the_drift_comparison_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    billable_site(site)
    page = tmp_path / "drift.txt"

    status, out, err = cli(
        site, "report", "drift", "--as-of", "2026-03-10T00:00:00", "--out", str(page)
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "STATEMENT AGAINST INVOICES" in written
    assert "The books agree" in written
    assert "wrote the statement comparison" in out


def test_the_drift_page_and_the_table_agree(site: Path, tmp_path: Path) -> None:
    billable_site(site)
    page = tmp_path / "drift.txt"

    status, _out, err = cli(
        site, "report", "drift", "--as-of", "2026-03-10T00:00:00", "--out", str(page)
    )
    assert status == 0, err
    rows = answer(site, "report", "drift")
    written = page.read_text(encoding="utf-8")

    assert "Carriers" in written
    assert str(len(rows)) in written
    difference = sum(row["difference_cents"] for row in rows)  # type: ignore[index]
    assert f"${abs(difference) / 100:.2f}" in written
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_credit_notes_can_be_read_per_carrier(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err

    rolled = answer(site, "credit", "list", "--facility", facility_id, "--by-carrier")

    assert len(rolled) == 1
    assert rolled[0]["carrier_id"] == carrier_id  # type: ignore[index]
    assert rolled[0]["notes"] == 1  # type: ignore[index]
    assert rolled[0]["credited_cents"] == 500  # type: ignore[index]


def test_the_two_credit_roll_ups_are_not_asked_for_at_once(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _out, err = cli(
        site, "credit", "list", "--facility", facility_id, "--by-carrier", "--by-month"
    )

    assert status != 0
    assert "not both" in err


def test_the_credit_roll_ups_print_a_table(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err

    status, out, err = cli(site, "credit", "list", "--facility", facility_id, "--by-carrier")
    assert status == 0, err
    assert "CARRIER" in out
    assert "credited in the window $5.00" in out

    status, out, err = cli(site, "credit", "list", "--facility", facility_id, "--by-month")
    assert status == 0, err
    assert "MONTH" in out
    assert "credited in the window $5.00" in out


def test_the_portfolio_page_names_a_site_that_is_disputed(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "dispute", "open", "--invoice", invoice_id, "--reason", "detention wrong"
    )
    assert status == 0, err
    page = tmp_path / "portfolio.txt"

    status, _out, err = cli(
        site, "report", "portfolio", "--as-of", "2026-03-10T00:00:00", "--out", str(page)
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "disputes / trailers" in written


def test_the_invoice_list_can_be_written_as_a_sheet(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    sheet = tmp_path / "invoices.txt"

    status, out, err = cli(
        site,
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--out",
        str(sheet),
    )

    assert status == 0, err
    written = sheet.read_text(encoding="utf-8")
    assert "INVOICES" in written
    assert "NORTH-2026-00001" in written
    assert "Still owed" in written
    assert "$50.00" in written
    assert "wrote the invoice list" in out


def test_the_invoice_sheet_says_what_it_was_filtered_to(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    sheet = tmp_path / "invoices.txt"

    status, _out, err = cli(
        site,
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--status",
        "issued",
        "--out",
        str(sheet),
    )

    assert status == 0, err
    written = sheet.read_text(encoding="utf-8")
    assert "Showing" in written
    assert "issued" in written
    assert "Still owed" in written
    assert "$50.00" in written


def test_late_money_can_be_read_month_by_month(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    months = answer(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--carrier",
        carrier_id,
        "--by-month",
    )

    assert len(months) == 1
    assert months[0]["invoices"] == 1  # type: ignore[index]
    assert months[0]["outstanding_cents"] == 5000  # type: ignore[index]
    assert months[0]["month_start"].endswith("-01")  # type: ignore[index]


def test_the_late_month_cut_prints_a_table(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--by-month",
    )

    assert status == 0, err
    assert "MONTH" in out
    assert "overdue in the window $50.00" in out


def test_the_drift_comparison_exports_as_csv(site: Path, tmp_path: Path) -> None:
    billable_site(site)
    rows = tmp_path / "drift.csv"

    status, out, err = cli(site, "report", "drift", "--export", str(rows))

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ("carrier_id,carrier_name,statement_cents,invoices_cents,difference_cents")
    assert len(lines) == 2
    assert ",ACME," in lines[1]
    assert lines[1].endswith(",0")
    assert "wrote the statement comparison" in out


def test_an_invoice_trail_exports_as_csv(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00")
    assert status == 0, err
    rows = tmp_path / "history.csv"

    status, out, err = cli(site, "invoice", "history", "--id", invoice_id, "--export", str(rows))

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "occurred_at,kind,reference,amount_cents,balance_cents"
    assert len(lines) == 3
    assert ",receipt," in lines[-1]
    assert lines[-1].endswith(",4000")
    assert "wrote the history" in out


def test_the_trail_export_and_the_table_agree(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00")
    rows = tmp_path / "history.csv"

    cli(site, "invoice", "history", "--id", invoice_id, "--export", str(rows))
    trail = answer(site, "invoice", "history", "--id", invoice_id)

    csv_rows = rows.read_text(encoding="utf-8").splitlines()[1:]
    assert len(csv_rows) == len(trail)  # type: ignore[arg-type]
    assert csv_rows[-1].split(",")[-1] == str(trail[-1]["balance_cents"])  # type: ignore[index]
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_the_invoice_list_exports_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    rows = tmp_path / "invoices.csv"

    status, out, err = cli(
        site,
        "invoice",
        "list",
        "--facility",
        facility_id,
        "--status",
        "issued",
        "--export",
        str(rows),
    )

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("number,carrier_id,status,period_start")
    assert len(lines) == 2
    assert lines[1].startswith("NORTH-2026-00001,")
    assert ",issued," in lines[1]
    assert lines[1].endswith(",5000")
    assert "wrote the invoice list" in out


def test_the_invoice_csv_and_the_table_name_the_same_invoices(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    rows = tmp_path / "invoices.csv"

    cli(site, "invoice", "list", "--facility", facility_id, "--export", str(rows))
    listed = answer(site, "invoice", "list", "--facility", facility_id)

    csv_numbers = [line.split(",")[0] for line in rows.read_text(encoding="utf-8").splitlines()[1:]]
    assert csv_numbers == [row["number"] for row in listed]  # type: ignore[index]
    assert answer(site, "money", "check") == {"problems": 0, "findings": []}


def test_the_aging_roll_up_exports_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    rows = tmp_path / "aging.csv"

    status, out, err = cli(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-10T00:00:00",
        "--by-carrier",
        "--export",
        str(rows),
    )

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("carrier_name,")
    assert lines[0].endswith(",total_cents")
    assert len(lines) == 2
    assert lines[1].startswith("ACME,")
    assert "wrote the aging roll-up" in out


def test_the_aging_csv_and_the_table_total_the_same_money(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    rows = tmp_path / "aging.csv"

    cli(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-10T00:00:00",
        "--by-carrier",
        "--export",
        str(rows),
    )
    rolled = answer(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-10T00:00:00",
        "--by-carrier",
    )

    csv_total = int(rows.read_text(encoding="utf-8").splitlines()[1].split(",")[-1])
    assert csv_total == rolled[0]["total_cents"]  # type: ignore[index]
