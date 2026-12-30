"""The payment commands: money in, then which invoices it paid.

A receipt and the invoices it settles are two facts, and the commands are the only
place an operator can say the second one. These run them through the real parser
and the real database, and they check that the invoice a cheque paid shows that
money on its own page even when the cheque arrived against another invoice.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import allocate, billable_site, cli, receive
from tests.support import payload


def test_money_is_received_and_then_applied(site: Path) -> None:
    _, _, invoice_id = billable_site(site)

    receipt = receive(site, invoice_id, "120.00", reference="CHQ-1")

    assert receipt["amount_cents"] == 12000
    assert receipt["unallocated_cents"] == 12000

    status, out = allocate(site, receipt["id"], invoice_id, "50.00")

    assert status == 0
    applied = payload(out)
    assert applied["allocations"] == [{"invoice_id": invoice_id, "amount_cents": 5000}]  # type: ignore[index]
    assert applied["unallocated_cents"] == 7000  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "show", "--id", receipt["id"])
    assert status == 0, err
    shown = payload(out)
    assert shown["unallocated_cents"] == 7000  # type: ignore[index]
    assert shown["reference"] == "CHQ-1"  # type: ignore[index]


def test_the_invoice_closes_when_the_receipt_covers_it(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "50.00")

    status, _ = allocate(site, receipt["id"], invoice_id, "50.00")

    assert status == 0
    assert (
        payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])["status"] == "paid"  # type: ignore[index]
    )


def test_allocating_more_than_the_invoice_owes_is_refused(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "120.00")

    status, out = allocate(site, receipt["id"], invoice_id, "60.00")

    assert status == 1
    assert json.loads(out)["code"] == "E_CONFLICT"


def test_the_plain_output_names_what_is_left(site: Path) -> None:
    _, _, invoice_id = billable_site(site)

    status, out, err = cli(
        site, "payment", "receive", "--invoice", invoice_id, "--amount", "120.00"
    )

    assert status == 0, err
    assert "nothing applied yet" in out


def test_a_spread_dry_run_names_the_invoices_and_changes_nothing(site: Path) -> None:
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
        "30.00",
        "--reference",
        "CHQ-9",
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "spread", "--id", receipt_id, "--dry-run")
    assert status == 0, err
    preview = payload(out)
    assert preview["dry_run"] is True  # type: ignore[index]
    assert preview["would_apply"] == [  # type: ignore[index]
        {"invoice_id": invoice_id, "number": "NORTH-2026-00001", "amount_cents": 3000}
    ]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["outstanding_cents"] == 5000
    assert invoice["status"] == "issued"
    receipt = payload(cli(site, "--json", "payment", "show", "--id", receipt_id)[1])
    assert receipt["unallocated_cents"] == 3000

    status, out, err = cli(site, "--json", "payment", "spread", "--id", receipt_id)
    assert status == 0, err
    assert payload(out)["allocations"] == [{"invoice_id": invoice_id, "amount_cents": 3000}]  # type: ignore[index]
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["outstanding_cents"] == 2000


def test_a_spread_dry_run_refuses_a_receipt_that_holds_nothing(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "50.00")
    status, _applied = allocate(site, receipt["id"], invoice_id, "50.00")
    assert status == 0

    status, _out, err = cli(site, "payment", "spread", "--id", receipt["id"], "--dry-run")
    assert status != 0
    assert "holds no money left to apply" in err


def test_a_settle_can_be_looked_at_before_it_is_written(site: Path) -> None:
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
        "30.00",
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]

    status, out, err = cli(
        site, "--json", "payment", "settle", "--invoice", invoice_id, "--dry-run"
    )
    assert status == 0, err
    preview = payload(out)
    assert preview["dry_run"] is True  # type: ignore[index]
    assert preview["applied"] == [{"payment_id": receipt_id, "amount_cents": 3000}]  # type: ignore[index]
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["outstanding_cents"] == 5000

    status, out, err = cli(
        site, "--json", "payment", "settle", "--carrier", carrier_id, "--dry-run"
    )
    assert status == 0, err
    sweep = payload(out)
    assert sweep["invoices"][0]["invoice_id"] == invoice_id  # type: ignore[index]
    assert sweep["invoices"][0]["amount_cents"] == 3000  # type: ignore[index]
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["outstanding_cents"] == 5000

    status, _, err = cli(site, "payment", "settle", "--carrier", carrier_id)
    assert status == 0, err
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["outstanding_cents"] == 2000


def test_a_carrier_remittance_lists_what_it_paid_in_a_window(site: Path) -> None:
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
        "30.00",
        "--reference",
        "CHQ-9",
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    status, _out, err = cli(
        site,
        "payment",
        "receive",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reference",
        "OLD",
    )
    assert status == 0, err

    advices = payload(
        cli(
            site,
            "--json",
            "payment",
            "remittance",
            "--by-carrier",
            "--facility",
            facility_id,
            "--carrier",
            carrier_id,
        )[1]
    )

    by_reference = {row["reference"]: row for row in advices}  # type: ignore[index]
    assert sorted(by_reference) == ["CHQ-9", "OLD"]
    assert by_reference["CHQ-9"]["payment_id"] == receipt_id  # type: ignore[index]
    assert by_reference["CHQ-9"]["unapplied_cents"] == 3000  # type: ignore[index]
    assert by_reference["CHQ-9"]["invoices"] == []  # type: ignore[index]


def test_a_carrier_remittance_window_leaves_out_what_came_before(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
        "TODAY",
    )
    assert status == 0, err

    later = payload(
        cli(
            site,
            "--json",
            "payment",
            "remittance",
            "--by-carrier",
            "--facility",
            facility_id,
            "--carrier",
            carrier_id,
            "--after",
            "2099-01-01",
        )[1]
    )

    assert later == []


def test_a_carrier_remittance_refuses_a_backwards_window(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, _out, err = cli(
        site,
        "payment",
        "remittance",
        "--by-carrier",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--after",
        "2026-04-01",
        "--before",
        "2026-03-01",
    )

    assert status != 0
    assert "--after is later than --before" in err


def test_a_remittance_without_an_id_or_a_carrier_is_refused(site: Path) -> None:
    status, _out, err = cli(site, "payment", "remittance")

    assert status != 0
    assert "give --id" in err


def test_the_carrier_summary_is_written_to_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
        "CHQ-9",
    )
    assert status == 0, err
    page = tmp_path / "remittance.txt"

    status, out, err = cli(
        site,
        "payment",
        "remittance",
        "--by-carrier",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "REMITTANCE SUMMARY" in written
    assert "CHQ-9" in written
    assert "$30.00" in written
    assert "wrote the carrier's remittance summary" in out


def test_the_carrier_summary_exports_the_same_rows(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
        "CHQ-9",
    )
    assert status == 0, err
    rows = tmp_path / "remittance.csv"

    status, _out, err = cli(
        site,
        "payment",
        "remittance",
        "--by-carrier",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--export",
        str(rows),
    )

    assert status == 0, err
    text = rows.read_text(encoding="utf-8").splitlines()
    assert text[0] == (
        "received_at,reference,amount_cents,applied_cents,unapplied_cents,invoice_numbers"
    )
    assert len(text) == 2
    assert ",CHQ-9,3000,0,3000," in text[1]


def test_the_held_money_can_be_read_per_carrier(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
        "CHQ-9",
    )
    assert status == 0, err

    rolled = payload(
        cli(
            site,
            "--json",
            "payment",
            "unapplied",
            "--by-carrier",
            "--facility",
            facility_id,
        )[1]
    )

    assert rolled["total_cents"] == 3000  # type: ignore[index]
    assert len(rolled["carriers"]) == 1  # type: ignore[index]
    assert rolled["carriers"][0]["held_cents"] == 3000  # type: ignore[index]
    assert rolled["carriers"][0]["receipt_count"] == 1  # type: ignore[index]
    assert rolled["carriers"][0]["oldest_days"] == 0  # type: ignore[index]


def test_the_held_money_page_names_the_site(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
    )
    assert status == 0, err
    page = tmp_path / "held.txt"

    status, out, err = cli(
        site,
        "payment",
        "unapplied",
        "--by-carrier",
        "--facility",
        facility_id,
        "--out",
        str(page),
    )

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "MONEY HELD ON ACCOUNT" in written
    assert "North Yard" in written
    assert "$30.00" in written
    assert "wrote the money held on account" in out


def test_the_held_money_page_needs_a_site(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _out, err = cli(
        site, "payment", "unapplied", "--by-carrier", "--out", str(tmp_path / "held.txt")
    )

    assert status != 0
    assert "give --facility with --out" in err


def test_the_held_money_roll_up_exports_the_same_rows(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
    )
    assert status == 0, err
    rows = tmp_path / "held.csv"

    status, _out, err = cli(
        site,
        "payment",
        "unapplied",
        "--by-carrier",
        "--facility",
        facility_id,
        "--export",
        str(rows),
    )

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "carrier_name,receipt_count,held_cents,oldest_held_on,oldest_days"
    assert ",1,3000," in lines[1]


def test_the_held_money_can_be_cut_by_month(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
    )
    assert status == 0, err

    months = payload(
        cli(
            site,
            "--json",
            "payment",
            "unapplied",
            "--by-month",
            "--facility",
            facility_id,
        )[1]
    )

    assert len(months) == 1  # type: ignore[arg-type]
    assert months[0]["receipt_count"] == 1  # type: ignore[index]
    assert months[0]["held_cents"] == 3000  # type: ignore[index]
    assert months[0]["month_start"].endswith("-01")  # type: ignore[index]


def test_the_two_held_money_cuts_are_not_asked_for_at_once(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _out, err = cli(
        site,
        "payment",
        "unapplied",
        "--facility",
        facility_id,
        "--by-carrier",
        "--by-month",
    )

    assert status != 0
    assert "not both" in err


def test_the_held_money_roll_ups_print_a_table(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
    )
    assert status == 0, err

    status, out, err = cli(site, "payment", "unapplied", "--by-carrier", "--facility", facility_id)
    assert status == 0, err
    assert "CARRIER" in out
    assert "total held $30.00" in out

    status, out, err = cli(site, "payment", "unapplied", "--by-month", "--facility", facility_id)
    assert status == 0, err
    assert "MONTH" in out
    assert "total held $30.00" in out


def test_a_receipt_position_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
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
        "30.00",
        "--reference",
        "CHQ-9",
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    status, _out, err = cli(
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
    page = tmp_path / "receipt.txt"

    status, out, err = cli(site, "payment", "show", "--id", receipt_id, "--out", str(page))

    assert status == 0, err
    written = page.read_text(encoding="utf-8")
    assert "RECEIPT POSITION" in written
    assert "CHQ-9" in written
    assert "NORTH-2026-00001" in written
    assert "$10.00" in written
    assert "wrote the receipt position" in out


def test_the_receipt_page_and_the_screen_hold_the_same_money(site: Path, tmp_path: Path) -> None:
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
        "30.00",
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    cli(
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
    page = tmp_path / "receipt.txt"

    cli(site, "payment", "show", "--id", receipt_id, "--out", str(page))
    shown = payload(cli(site, "--json", "payment", "show", "--id", receipt_id)[1])

    assert shown["unallocated_cents"] == 1000  # type: ignore[index]
    assert "$10.00" in page.read_text(encoding="utf-8")
    assert payload(cli(site, "--json", "money", "check")[1]) == {"problems": 0, "findings": []}


def test_the_held_months_export_as_csv(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, _out, err = cli(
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
    )
    assert status == 0, err
    rows = tmp_path / "held-months.csv"

    status, out, err = cli(
        site,
        "payment",
        "unapplied",
        "--by-month",
        "--facility",
        facility_id,
        "--export",
        str(rows),
    )

    assert status == 0, err
    lines = rows.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "month_start,receipt_count,held_cents,oldest_days"
    assert lines[1].endswith(",1,3000,0")
    assert "wrote the money held on account" in out
