"""One receipt, read back: its page, its trail, its date, and where it is held.

The account-level tests live beside this file; these are the questions an operator
asks about a single cheque, and the answers have to match the ones the account gives.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.integration.test_refund_on_account import (
    LATE,
    apply_to,
    receipt_with_money_on_account,
    receive,
)
from tests.support import payload


def test_a_receipt_page_shows_the_money_that_went_back(site: Path) -> None:
    """The cheque's page answers what it paid, what it still holds, and what went out."""

    _facility_id, _carrier_id, receipt_id = receipt_with_money_on_account(site)

    status, out, err = cli(site, "--json", "payment", "show", "--id", receipt_id)
    assert status == 0, err
    shown = payload(out)
    assert shown["amount_cents"] == 6000  # type: ignore[index]
    assert shown["refunded_cents"] == 1000  # type: ignore[index]
    assert shown["unallocated_cents"] == 0  # type: ignore[index]
    assert len(shown["refunds"]) == 1  # type: ignore[arg-type,index]
    assert shown["refunds"][0]["amount_cents"] == 1000  # type: ignore[index]
    assert shown["refunds"][0]["reason"] == "cheque was for more than the bill"  # type: ignore[index]

    status, out, err = cli(site, "payment", "show", "--id", receipt_id)
    assert status == 0, err
    assert "SENT BACK" in out
    assert "unallocated $0.00" in out


def test_a_receipt_with_nothing_sent_back_says_so_by_saying_nothing(site: Path) -> None:
    """A page that carries no refunds prints no refund table and reports zero."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "20.00")

    status, out, err = cli(site, "--json", "payment", "show", "--id", receipt_id)
    assert status == 0, err
    shown = payload(out)
    assert shown["refunded_cents"] == 0  # type: ignore[index]
    assert shown["refunds"] == []  # type: ignore[index]
    assert shown["unallocated_cents"] == 2000  # type: ignore[index]

    status, out, err = cli(site, "payment", "show", "--id", receipt_id)
    assert status == 0, err
    assert "SENT BACK" not in out


def test_unapplied_money_can_be_asked_for_one_site_at_a_time(site: Path) -> None:
    """A site's bookkeeper asks about that site, not the whole company."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receive(site, invoice_id, "30.00")

    status, out, err = cli(site, "--json", "payment", "unapplied", "--facility", _facility_id)
    assert status == 0, err
    held = payload(out)
    assert len(held["receipts"]) == 1  # type: ignore[arg-type,index]
    assert held["receipts"][0]["unallocated_cents"] == 3000  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "unapplied", "--facility", "fac_missing")
    assert status == 0, err
    assert payload(out)["receipts"] == []  # type: ignore[index]


def test_a_receipt_asks_for_a_bill_or_a_carrier_and_site(site: Path) -> None:
    """Neither, or both, is a question the command refuses to guess at."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    for extra in (
        [],
        ["--invoice", invoice_id, "--carrier", carrier_id, "--facility", facility_id],
        ["--carrier", carrier_id],
    ):
        status, out, err = cli(site, "--json", "payment", "receive", *extra, "--amount", "10.00")
        assert status != 0
        assert "--invoice" in out + err


def test_a_receipt_has_a_trail_of_its_own(site: Path, tmp_path: Path) -> None:
    """What arrived, what it paid, what went back, and what it still holds."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "60.00")
    apply_to(site, receipt_id, invoice_id, "50.00")
    status, _out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "10.00",
        "--reason",
        "cheque was for more than the bill",
    )
    assert status == 0, err

    status, out, err = cli(site, "--json", "payment", "history", "--id", receipt_id)
    assert status == 0, err
    entries = payload(out)
    assert [entry["kind"] for entry in entries] == ["received", "applied", "sent back"]  # type: ignore[index]
    assert entries[0]["held_cents"] == 6000  # type: ignore[index]
    assert entries[1]["held_cents"] == 1000  # type: ignore[index]
    assert entries[2]["held_cents"] == 0  # type: ignore[index]

    page = tmp_path / "receipt.txt"
    status, out, err = cli(site, "payment", "history", "--id", receipt_id, "--out", str(page))
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "RECEIPT" in text
    assert "Still held" in text


def test_a_receipt_can_be_dated_to_the_day_the_money_landed(site: Path) -> None:
    """A cheque that arrived on the 3rd and was typed in later belongs to the 3rd."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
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
        "25.00",
        "--received-at",
        "2026-06-03T09:00:00",
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "history", "--id", receipt_id)
    assert status == 0, err
    assert payload(out)[0]["occurred_at"].startswith("2026-06-03")  # type: ignore[index]

    in_june = payload(
        cli(
            site,
            "--json",
            "report",
            "cash",
            "--facility",
            facility_id,
            "--start",
            "2026-06-01T00:00:00",
            "--end",
            "2026-07-01T00:00:00",
        )[1]
    )
    assert [row["payment_id"] for row in in_june] == [receipt_id]  # type: ignore[index]


def test_a_receipt_cannot_be_dated_in_the_future(site: Path) -> None:
    """Money cannot arrive before it arrives."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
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
        "25.00",
        "--received-at",
        "2099-01-01T00:00:00",
    )

    assert status != 0
    assert "has not happened yet" in out + err


def test_a_refund_can_be_dated_to_the_day_it_left(site: Path) -> None:
    """The refund report and the statement read the day the money went back."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")

    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "overcharged",
        "--refunded-at",
        "2026-06-10T10:00:00",
    )
    assert status == 0, err
    assert payload(out)["refunded_at"].startswith("2026-06-10")  # type: ignore[index]

    june = payload(
        cli(
            site,
            "--json",
            "report",
            "refunds",
            "--facility",
            facility_id,
            "--start",
            "2026-06-01T00:00:00",
            "--end",
            "2026-07-01T00:00:00",
        )[1]
    )
    assert june[0]["total_cents"] == 2000  # type: ignore[index]


def test_a_refund_cannot_be_dated_in_the_future(site: Path) -> None:
    """Money cannot go back before it goes back."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")
    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "overcharged",
        "--refunded-at",
        "2099-01-01T00:00:00",
    )

    assert status != 0
    assert "has not happened yet" in out + err


def test_the_refunds_page_lists_each_refund_with_its_reason(site: Path, tmp_path: Path) -> None:
    """Totals first, then the movements a carrier can check against its bank."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")
    status, _out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "15.00",
        "--reason",
        "detention waived",
    )
    assert status == 0, err

    page = tmp_path / "refunds.txt"
    status, _out, err = cli(
        site,
        "report",
        "refunds",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
        "--out",
        str(page),
    )
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "REFUNDS" in text
    assert "Refunded in the period" in text
    assert "detention waived" in text
    assert "$15.00" in text


def test_the_aging_report_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    """The sheet and the screen read the same buckets on the same day."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)
    page = tmp_path / "aging.txt"

    status, _out, err = cli(
        site,
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--out",
        str(page),
    )
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "OUTSTANDING BY AGE" in text
    assert "Owed in total" in text
    assert "$50.00" in text

    status, out, err = cli(
        site, "--json", "report", "aging", "--facility", facility_id, "--as-of", LATE
    )
    assert status == 0, err
    assert sum(bucket["total_cents"] for bucket in payload(out)) == 5000  # type: ignore[index]


def test_the_late_report_offers_a_charge_and_posts_nothing(site: Path) -> None:
    """What is overdue, how late, and what a late charge would come to at a rate."""

    facility_id, carrier_id, invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--rate-bps",
        "1200",
    )
    assert status == 0, err
    rows = payload(out)
    assert [row["carrier_id"] for row in rows] == [carrier_id]  # type: ignore[index]
    assert rows[0]["outstanding_cents"] == 5000  # type: ignore[index]
    assert rows[0]["charge_cents"] > 0  # type: ignore[index]
    assert rows[0]["detail"][0]["number"]  # type: ignore[index]

    # Nothing was posted: the invoice still owes what it owed.
    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert payload(out)["outstanding_cents"] == 5000  # type: ignore[index]


def test_a_grace_period_holds_the_late_report_quiet(site: Path) -> None:
    """A site that allows a month before it calls anything late sees nothing."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--grace",
        "100000",
    )
    assert status == 0, err
    assert payload(out) == []

    status, out, err = cli(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--grace",
        "100000",
    )
    assert status == 0, err
    assert "nothing is late" in out


def test_the_late_page_shows_the_terms_it_was_measured_at(site: Path, tmp_path: Path) -> None:
    """A page that shows a charge shows the grace and the rate behind it."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)
    page = tmp_path / "late.txt"

    status, _out, err = cli(
        site,
        "report",
        "late",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--grace",
        "7",
        "--rate-bps",
        "1200",
        "--out",
        str(page),
    )
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "LATE PAYMENT" in text
    assert "7 days" in text
    assert "12.0% a year" in text
    assert "Overdue in total" in text
    assert "Charge in total" in text


def test_a_site_can_read_its_cash_week_by_week(site: Path) -> None:
    """Money in, money out and the net, grouped into the weeks the staff worked."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")
    status, _out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "overcharged",
        "--refunded-at",
        "2026-06-10T10:00:00",
    )
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "report",
        "facility-reconciliation",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
        "--by-week",
    )
    assert status == 0, err
    weeks = payload(out)
    assert len(weeks) == 2  # type: ignore[arg-type]
    assert weeks[0]["week_start"] == "2026-06-08"  # type: ignore[index]
    assert weeks[0]["refunds_cents"] == 2000  # type: ignore[index]
    assert weeks[0]["net_cents"] == -2000  # type: ignore[index]

    status, out, err = cli(
        site,
        "--json",
        "report",
        "facility-reconciliation",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
    )
    assert status == 0, err
    assert payload(out)[0]["carrier_id"] == carrier_id  # type: ignore[index]


def test_the_drift_report_says_every_carrier_agrees(site: Path) -> None:
    """An ordinary account agrees with itself, and the report says so plainly."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")

    status, out, err = cli(site, "--json", "report", "drift")
    assert status == 0, err
    rows = payload(out)
    assert [row["carrier_id"] for row in rows] == [carrier_id]  # type: ignore[index]
    assert rows[0]["difference_cents"] == 0  # type: ignore[index]
    assert rows[0]["statement_cents"] == 0  # type: ignore[index]
    assert rows[0]["invoices_cents"] == 0  # type: ignore[index]

    status, out, err = cli(site, "report", "drift", "--carrier", carrier_id)
    assert status == 0, err
    assert "all 1 carrier(s) agree" in out


def test_the_drift_report_reads_in_plain_words(site: Path) -> None:
    """The table names the difference and a footer counts the carriers that differ."""

    _facility_id, carrier_id, invoice_id = billable_site(site)

    status, out, err = cli(site, "report", "drift", "--carrier", carrier_id)
    assert status == 0, err
    assert "STATEMENT" in out
    assert "all 1 carrier(s) agree" in out
    assert invoice_id not in out


def test_a_receipt_trail_can_be_exported_for_a_sheet(site: Path, tmp_path: Path) -> None:
    """The CSV carries the same walk the page prints, one row per step."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")
    target = tmp_path / "trail.csv"

    status, _out, err = cli(site, "payment", "history", "--id", receipt_id, "--export", str(target))
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "receipt_id,occurred_at,kind,reference,amount_cents,held_cents"
    assert len(rows) == 3
    assert ",received," in rows[1]
    assert rows[1].endswith(",5000,5000")
    assert ",applied," in rows[2]
    assert rows[2].endswith(",-5000,0")


def test_the_weekly_view_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    """The page keeps the weeks and the totals the table shows."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    receive(site, invoice_id, "30.00")
    page = tmp_path / "weeks.txt"

    status, _out, err = cli(
        site,
        "report",
        "facility-reconciliation",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
        "--by-week",
        "--out",
        str(page),
    )
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "CASH BY WEEK" in text
    assert "Net for the period" in text
    assert "Still held from these weeks" in text
    assert "$30.00" in text


def test_the_held_report_ages_every_cheque_nobody_applied(site: Path) -> None:
    """A holding is the office's mistake, and the report says how long it has stood."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "40.00")

    status, out, err = cli(
        site, "--json", "report", "held", "--as-of", LATE, "--carrier", carrier_id
    )
    assert status == 0, err
    rows = payload(out)
    assert [row["receipt_id"] for row in rows] == [receipt_id]  # type: ignore[index]
    assert rows[0]["held_cents"] == 4000  # type: ignore[index]
    assert rows[0]["age_days"] > 30  # type: ignore[index]
    assert rows[0]["stale"] is True  # type: ignore[index]

    status, out, err = cli(site, "report", "held", "--as-of", LATE, "--facility", facility_id)
    assert status == 0, err
    assert "older than 30 days" in out


def test_the_remittance_advice_names_the_invoice_it_paid(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "50.00")
    apply_to(site, receipt_id, invoice_id, "50.00")

    status, out, err = cli(site, "--json", "payment", "remittance", "--id", receipt_id)
    assert status == 0, err
    advice = payload(out)
    assert advice["amount_cents"] == 5000  # type: ignore[index]
    assert advice["applied_cents"] == 5000  # type: ignore[index]
    assert advice["unapplied_cents"] == 0  # type: ignore[index]
    assert advice["lines"][0]["number"] == "NORTH-2026-00001"  # type: ignore[index]
    assert advice["lines"][0]["still_owed_cents"] == 0  # type: ignore[index]

    page = tmp_path / "advice.txt"
    status, out, err = cli(site, "payment", "remittance", "--id", receipt_id, "--out", str(page))
    assert status == 0, err
    text = page.read_text(encoding="utf-8")
    assert "REMITTANCE ADVICE" in text
    assert "NORTH-2026-00001" in text
    assert "Held on account" in text
    assert "wrote the remittance advice" in out


def test_a_remittance_for_a_part_payment_shows_what_is_left(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "20.00")

    status, out, err = cli(site, "payment", "remittance", "--id", receipt_id)
    assert status == 0, err
    assert "applied $0.00, held on account $20.00" in out

    apply_to(site, receipt_id, invoice_id, "20.00")
    status, out, err = cli(site, "payment", "remittance", "--id", receipt_id)
    assert status == 0, err
    assert "applied $20.00, held on account $0.00" in out

    status, out, err = cli(site, "--json", "payment", "remittance", "--id", receipt_id)
    assert status == 0, err
    assert payload(out)["lines"][0]["still_owed_cents"] == 3000  # type: ignore[index]


def test_the_remittance_advice_exports_the_rows_it_prints(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "30.00")
    apply_to(site, receipt_id, invoice_id, "30.00")
    target = tmp_path / "remittance.csv"

    status, out, err = cli(
        site, "payment", "remittance", "--id", receipt_id, "--export", str(target)
    )
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "invoice_number,invoice_total_cents,applied_cents,still_owed_cents"
    assert rows[1] == "NORTH-2026-00001,5000,3000,2000"
    assert "wrote the remittance advice" in out


def test_the_held_money_page_is_the_queue_the_office_works(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = receipt_with_money_on_account(site)
    target = tmp_path / "held.txt"

    status, out, err = cli(
        site,
        "report",
        "held",
        "--as-of",
        LATE,
        "--facility",
        facility_id,
        "--out",
        str(target),
    )
    assert status == 0, err
    page = target.read_text(encoding="utf-8")
    assert "MONEY HELD ON ACCOUNT" in page
    assert "Held in all" in page
    assert "Older than a month" in page
    assert "wrote the held money page" in out


def test_the_held_page_needs_a_facility_to_put_on_it(site: Path, tmp_path: Path) -> None:
    receipt_with_money_on_account(site)

    status, _out, err = cli(
        site, "report", "held", "--as-of", LATE, "--out", str(tmp_path / "held.txt")
    )

    assert status != 0
    assert "--out needs --facility" in err


def test_the_unapplied_receipts_export_as_rows(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "40.00",
        "--reference",
        "CHQ-77",
    )
    assert status == 0, err
    target = tmp_path / "unapplied.csv"

    status, out, err = cli(
        site,
        "payment",
        "unapplied",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--export",
        str(target),
    )
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == (
        "receipt_id,carrier_id,invoice_id,reference,received_at,amount_cents,unallocated_cents"
    )
    assert len(rows) == 2
    assert rows[1].split(",")[1] == carrier_id
    assert "wrote the unapplied receipts" in out


def test_the_held_money_exports_the_rows_the_page_shows(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--carrier",
        _carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "35.00",
        "--reference",
        "CHQ-88",
    )
    assert status == 0, err
    target = tmp_path / "held.csv"

    status, out, err = cli(
        site, "report", "held", "--as-of", LATE, "--facility", facility_id, "--export", str(target)
    )
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == (
        "receipt_id,carrier_id,facility_id,reference,received_at,held_cents,age_days,stale"
    )
    assert "CHQ-88" in rows[1]
    assert "3500" in rows[1]
    assert "wrote the held money rows" in out
