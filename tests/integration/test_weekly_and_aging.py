"""Detention read week by week, and the money aged per carrier.

Both are the same numbers the site-wide reports print, cut a second way, so these check
that the cut never invents a figure: the weeks add up to the bill and the carriers add up
to the site.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def test_detention_billed_can_be_read_week_by_week(site: Path) -> None:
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
        "--by-week",
    )
    assert status == 0, err
    weeks = payload(out)
    assert len(weeks) == 1  # type: ignore[arg-type]
    assert weeks[0]["total_cents"] == 5000  # type: ignore[index]
    assert weeks[0]["billable_minutes"] == 1440  # type: ignore[index]

    status, out, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--carrier",
        carrier_id,
        "--by-week",
    )
    assert status == 0, err
    assert "billed in the window $50.00" in out


def test_the_weekly_detention_page_names_the_week_it_was_earned(site: Path, tmp_path: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    target = tmp_path / "detention-weeks.txt"

    status, out, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        str(invoice["period_start"])[:10],
        "--end",
        str(invoice["period_end"])[:10],
        "--by-week",
        "--out",
        str(target),
    )
    assert status == 0, err
    page = target.read_text(encoding="utf-8")
    assert "DETENTION BY WEEK" in page
    assert "2026-03-02" in page
    assert "$50.00" in page
    assert "wrote the weekly detention page" in out


def test_the_weekly_detention_rows_export_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    target = tmp_path / "detention-weeks.csv"

    status, out, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        str(invoice["period_start"])[:10],
        "--end",
        str(invoice["period_end"])[:10],
        "--by-week",
        "--export",
        str(target),
    )
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "week_start,lines,billable_minutes,total_cents"
    assert rows[1] == "2026-03-02,1,1440,5000"
    assert "wrote the weekly detention rows" in out


def test_the_aging_report_can_be_asked_per_carrier(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    as_of = str(invoice["due_at"])[:10] + "T00:00:00"

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--by-carrier",
    )
    assert status == 0, err
    rolled = payload(out)
    assert len(rolled) == 1  # type: ignore[arg-type]
    assert rolled[0]["carrier_id"] == carrier_id  # type: ignore[index]
    assert rolled[0]["total_cents"] == 5000  # type: ignore[index]
    assert rolled[0]["oldest_band"] == "0-30 days"  # type: ignore[index]

    site_total = payload(
        cli(site, "--json", "report", "aging", "--facility", facility_id, "--as-of", as_of)[1]
    )
    assert sum(row["total_cents"] for row in rolled) == sum(  # type: ignore[index]
        bucket["total_cents"]
        for bucket in site_total  # type: ignore[index]
    )


def test_the_aging_bands_export_site_wide_and_per_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    as_of = str(invoice["due_at"])[:10] + "T00:00:00"
    site_file = tmp_path / "aging.csv"
    carrier_file = tmp_path / "aging-carriers.csv"

    status, out, err = cli(
        site,
        "export",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--out",
        str(site_file),
    )
    assert status == 0, err
    rows = site_file.read_text(encoding="utf-8").splitlines()
    assert rows[0] == "carrier_id,label,invoice_count,total_cents,promised_cents"
    assert rows[1] == ",0-30 days,1,5000,0"

    status, out, err = cli(
        site,
        "export",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--by-carrier",
        "--out",
        str(carrier_file),
    )
    assert status == 0, err
    carrier_rows = carrier_file.read_text(encoding="utf-8").splitlines()
    assert carrier_rows[1] == f"{carrier_id},0-30 days,1,5000,0"
    assert "wrote" in out


def test_refunds_can_be_read_week_by_week(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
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

    status, out, err = cli(
        site,
        "--json",
        "report",
        "refunds",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--by-week",
    )
    assert status == 0, err
    weeks = payload(out)
    assert weeks == [  # type: ignore[index]
        {
            "week_start": "2026-03-02",
            "refunds": 1,
            "total_cents": 1000,
            "on_account_cents": 1000,
        }
    ]

    per_carrier = payload(
        cli(
            site,
            "--json",
            "report",
            "refunds",
            "--facility",
            facility_id,
            "--start",
            "2026-03-01T00:00:00",
            "--end",
            "2026-04-01T00:00:00",
            "--carrier",
            carrier_id,
        )[1]
    )
    assert sum(row["total_cents"] for row in per_carrier) == 1000  # type: ignore[index]


def test_a_credit_note_carries_the_day_it_was_agreed(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)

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
        "agreed in March",
        "--raised-at",
        "2026-03-05T10:00:00",
    )
    assert status == 0, err
    note = payload(out)
    assert note["created_at"].startswith("2026-03-05")  # type: ignore[index]

    status, out, err = cli(
        site,
        "--json",
        "credit",
        "list",
        "--facility",
        facility_id,
    )
    assert status == 0, err
    assert payload(out)[0]["created_at"].startswith("2026-03-05")  # type: ignore[index]


def test_a_credit_note_can_be_taken_back_on_the_day_it_was(site: Path) -> None:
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
        "x",
    )
    assert status == 0, err
    note_id = payload(out)["id"]  # type: ignore[index]

    status, out, err = cli(
        site,
        "--json",
        "credit",
        "reverse",
        "--id",
        note_id,
        "--reason",
        "raised twice",
        "--reversed-at",
        "2026-03-06T09:00:00",
    )
    assert status == 0, err
    assert payload(out)["reversed_at"].startswith("2026-03-06")  # type: ignore[index]


def test_the_credit_list_can_be_asked_for_a_window_of_days(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "March note",
        "--raised-at",
        "2026-03-05T10:00:00",
    )
    assert status == 0, err

    in_march = payload(
        cli(
            site,
            "--json",
            "credit",
            "list",
            "--facility",
            facility_id,
            "--raised-after",
            "2026-03-01",
            "--raised-before",
            "2026-03-31",
        )[1]
    )
    assert len(in_march) == 1  # type: ignore[arg-type]

    in_april = payload(
        cli(
            site,
            "--json",
            "credit",
            "list",
            "--facility",
            facility_id,
            "--raised-after",
            "2026-04-01",
        )[1]
    )
    assert in_april == []


def test_the_credit_notes_export_the_rows_the_list_shows(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "March note",
        "--raised-at",
        "2026-03-05T10:00:00",
    )
    assert status == 0, err
    target = tmp_path / "credits.csv"

    status, out, err = cli(
        site,
        "credit",
        "list",
        "--facility",
        facility_id,
        "--raised-after",
        "2026-03-01",
        "--raised-before",
        "2026-03-31",
        "--export",
        str(target),
    )
    assert status == 0, err
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0] == (
        "number,invoice_id,carrier_id,raised_at,amount_cents,tax_cents,reason,reversed_at"
    )
    assert "2026-03-05" in rows[1]
    assert ",500,0,March note," in rows[1]
    assert "wrote the credit notes" in out

    empty = tmp_path / "credits-april.csv"
    status, _, err = cli(
        site,
        "credit",
        "list",
        "--facility",
        facility_id,
        "--raised-after",
        "2026-04-01",
        "--export",
        str(empty),
    )
    assert status == 0, err
    assert empty.read_text(encoding="utf-8").splitlines() == [
        "number,invoice_id,carrier_id,raised_at,amount_cents,tax_cents,reason,reversed_at"
    ]


def test_the_statement_can_be_cut_into_weeks(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "20.00")
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        "2027-12-31T00:00:00",
        "--by-week",
    )
    assert status == 0, err
    weeks = payload(out)
    assert len(weeks) == 1  # type: ignore[arg-type]
    assert weeks[0]["billed_cents"] == 5000  # type: ignore[index]
    assert weeks[0]["paid_cents"] == 2000  # type: ignore[index]
    assert weeks[0]["net_cents"] == 3000  # type: ignore[index]
    assert weeks[0]["closing_balance_cents"] == 3000  # type: ignore[index]

    whole = payload(
        cli(
            site,
            "--json",
            "report",
            "statement",
            "--carrier",
            carrier_id,
            "--start",
            "2026-01-01T00:00:00",
            "--end",
            "2027-12-31T00:00:00",
        )[1]
    )
    assert weeks[-1]["closing_balance_cents"] == whole["closing_balance_cents"]  # type: ignore[index]


def test_exposure_can_be_rolled_up_per_carrier(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    as_of = str(invoice["period_end"])[:10] + "T00:00:00"

    status, out, err = cli(
        site,
        "--json",
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--by-carrier",
    )
    assert status == 0, err
    rolled = payload(out)
    detail = payload(
        cli(site, "--json", "report", "exposure", "--facility", facility_id, "--as-of", as_of)[1]
    )
    assert sum(row["accrued_cents"] for row in rolled) == sum(  # type: ignore[index]
        row["accrued_cents"]
        for row in detail  # type: ignore[index]
    )
    for row in rolled:  # type: ignore[union-attr]
        if row["trailers"]:
            assert row["carrier_id"] == carrier_id


def test_cash_can_be_read_month_by_month(site: Path) -> None:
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
        "CHQ-5",
        "--received-at",
        "2026-03-05T10:00:00",
    )
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "report",
        "cash",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
        "--by-month",
    )
    assert status == 0, err
    months = payload(out)
    assert months == [  # type: ignore[index]
        {
            "month_start": "2026-03-01",
            "receipts_cents": 4000,
            "refunds_cents": 0,
            "net_cents": 4000,
            "held_cents": 4000,
        }
    ]

    status, out, err = cli(
        site,
        "report",
        "cash",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
        "--by-month",
    )
    assert status == 0, err
    assert "net for the period $40.00" in out


def test_detention_billed_can_be_read_month_by_month(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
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
        "--by-month",
    )

    assert status == 0, err
    months = payload(out)
    assert len(months) == 1  # type: ignore[arg-type]
    assert months[0]["month_start"].endswith("-01")  # type: ignore[index]
    assert months[0]["total_cents"] == 5000  # type: ignore[index]
    assert months[0]["billable_minutes"] == 1440  # type: ignore[index]


def test_the_monthly_detention_page_and_export_agree(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    start = str(invoice["period_start"])[:10]
    end = str(invoice["period_end"])[:10]
    page = tmp_path / "detention-months.txt"
    rows = tmp_path / "detention-months.csv"

    status, _out, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--by-month",
        "--out",
        str(page),
    )
    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "DETENTION BY MONTH" in written
    assert "Month of" in written
    assert "$50.00" in written

    status, _out, err = cli(
        site,
        "report",
        "detention",
        "--facility",
        facility_id,
        "--start",
        start,
        "--end",
        end,
        "--by-month",
        "--export",
        str(rows),
    )
    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "month_start,lines,billable_minutes,total_cents"
    assert lines[1].endswith(",1,1440,5000")


def test_refunds_can_be_read_month_by_month(site: Path) -> None:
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

    status, out, err = cli(
        site,
        "--json",
        "report",
        "refunds",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--by-month",
    )

    assert status == 0, err
    months = payload(out)
    assert months == [  # type: ignore[index]
        {
            "month_start": "2026-03-01",
            "refunds": 1,
            "total_cents": 1000,
            "on_account_cents": 1000,
        }
    ]


def test_the_refund_cuts_print_a_table_and_refuse_both(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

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
    )
    assert status == 0, err
    assert "nothing went back in this period" in out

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
        "--by-month",
    )

    assert status != 0
    assert "not both" in err


def test_what_is_accruing_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    as_of = str(invoice["period_end"])[:10] + "T00:00:00"
    page = tmp_path / "exposure.txt"

    status, out, err = cli(
        site,
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        as_of,
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "DETENTION ACCRUING" in written
    assert "Accruing in all" in written
    assert "wrote what is accruing" in out


def test_the_cash_months_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site,
        "payment",
        "receive",
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--received-at",
        "2026-03-04T09:00:00",
    )
    assert status == 0, err
    page = tmp_path / "cash-months.txt"

    status, out, err = cli(
        site,
        "report",
        "cash",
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
    assert "CASH BY MONTH" in written
    assert "2026-03 in $10.00" in written
    assert "Net in the period" in written
    assert "wrote the cash months" in out
