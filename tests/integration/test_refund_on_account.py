"""Money that arrived on a receipt and never reached an invoice.

A cheque is written for a round figure, so a receipt can hold money no invoice
ever used. Sending it back is a refund, but it is not a refund of an invoice:
these tests hold the two apart on every surface that shows either.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, statement_for
from tests.support import payload

LATE = "2027-06-01T00:00:00"


def closing_balance(site: Path, carrier_id: str) -> int:
    status, out, err = statement_for(site, carrier_id, as_json=True)
    assert status == 0, err
    return int(payload(out)["closing_balance_cents"])  # type: ignore[index]


def receipt_with_money_on_account(site: Path) -> tuple[str, str, str]:
    """A carrier paid 60 for a 50 bill, 10 of it went back, and the ids to prove it."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "60.00"
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    status, _out, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        "50.00",
    )
    assert status == 0, err
    status, out, err = cli(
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
    assert payload(out)["payment_id"] == receipt_id  # type: ignore[index]
    return facility_id, carrier_id, receipt_id


def test_money_that_reached_no_invoice_goes_back_from_the_receipt(site: Path) -> None:
    """A cheque for more than was owed leaves money on account, and that money goes back.

    The invoice it arrived against owes nothing again: the refund never touched it.
    What changes is the receipt's remainder, which is why the receipt cannot be
    allocated for money that has already left the building.
    """

    facility_id, carrier_id, receipt_id = receipt_with_money_on_account(site)
    invoice_id = payload(cli(site, "--json", "payment", "show", "--id", receipt_id)[1])[
        "allocations"
    ][0]["invoice_id"]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["refunded_cents"] == 0  # type: ignore[index]
    assert invoice["outstanding_cents"] == 0  # type: ignore[index]
    assert closing_balance(site, carrier_id) == 0

    shown = payload(cli(site, "--json", "payment", "show", "--id", receipt_id)[1])
    assert shown["unallocated_cents"] == 0  # type: ignore[index]
    unapplied = payload(cli(site, "--json", "payment", "unapplied")[1])
    assert unapplied["receipts"] == []  # type: ignore[index]

    cash = payload(
        cli(
            site,
            "--json",
            "report",
            "cash",
            "--facility",
            facility_id,
            "--start",
            "2026-01-01T00:00:00",
            "--end",
            LATE,
        )[1]
    )
    assert [row["kind"] for row in cash] == ["receipt", "refund"]  # type: ignore[index]
    status, out, err = cli(site, "--json", "money", "check")
    assert status == 0, out + err
    assert payload(out) == {"problems": 0, "findings": []}


def test_a_refund_is_listed_against_what_it_came_out_of(site: Path) -> None:
    """The receipt names its own refunds; the invoice lists only its own money."""

    _facility_id, _carrier_id, receipt_id = receipt_with_money_on_account(site)
    invoice_id = payload(cli(site, "--json", "payment", "show", "--id", receipt_id)[1])[
        "allocations"
    ][0]["invoice_id"]

    from_receipt = payload(cli(site, "--json", "refund", "list", "--payment", receipt_id)[1])
    assert [row["amount_cents"] for row in from_receipt] == [1000]  # type: ignore[index]
    from_invoice = payload(cli(site, "--json", "refund", "list", "--invoice", invoice_id)[1])
    assert from_invoice == []

    status, out, err = cli(
        site, "--json", "refund", "list", "--payment", receipt_id, "--invoice", invoice_id
    )
    assert status != 0
    assert "exactly one of --invoice or --payment" in out + err


def test_money_already_sent_back_cannot_be_spent_again(site: Path) -> None:
    """What left the building is not held, so neither an invoice nor a refund can use it."""

    _facility_id, _carrier_id, receipt_id = receipt_with_money_on_account(site)
    invoice_id = payload(cli(site, "--json", "payment", "show", "--id", receipt_id)[1])[
        "allocations"
    ][0]["invoice_id"]

    status, out, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )
    assert status != 0
    assert "cannot be applied" in out + err

    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "1.00",
        "--reason",
        "again",
    )
    assert status != 0
    assert "reached no invoice" in out + err


def test_the_statement_carries_money_on_account_beside_the_balance(site: Path) -> None:
    """A carrier calling about its account hears both numbers: what it owes, what we hold."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "60.00"
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    status, _out, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        "50.00",
    )
    assert status == 0, err

    status, out, err = statement_for(site, carrier_id, as_json=True)
    assert status == 0, err
    statement = payload(out)
    assert statement["closing_balance_cents"] == 0  # type: ignore[index]
    assert statement["on_account_cents"] == 1000  # type: ignore[index]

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
        "sent back",
    )
    assert status == 0, err
    status, out, err = statement_for(site, carrier_id, as_json=True)
    assert status == 0, err
    statement = payload(out)
    assert statement["closing_balance_cents"] == 0  # type: ignore[index]
    assert statement["on_account_cents"] == 0  # type: ignore[index]


def receive(site: Path, invoice_id: str, amount: str) -> str:
    """Record a receipt and answer with its id."""

    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", amount
    )
    assert status == 0, err
    return str(payload(out)["id"])  # type: ignore[index]


def apply_to(site: Path, receipt_id: str, invoice_id: str, amount: str) -> None:
    """Apply part of a receipt to its invoice."""

    status, _out, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        amount,
    )
    assert status == 0, err


def reconciliation(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The reconciliation rows for the window every money test uses."""

    status, out, err = cli(
        site,
        "--json",
        "report",
        "reconciliation",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
    )
    assert status == 0, err
    return payload(out)  # type: ignore[return-value]


def test_reconciliation_totals_the_rows_cash_prints(site: Path) -> None:
    """Money in, money out, and the net a bank statement is checked against."""

    facility_id, carrier_id, invoice_id = billable_site(site)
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
        "sent back",
    )
    assert status == 0, err

    rows = reconciliation(site, facility_id)
    assert len(rows) == 1
    assert rows[0]["carrier_id"] == carrier_id
    assert rows[0]["receipts_cents"] == 6000
    assert rows[0]["refunds_cents"] == 1000
    assert rows[0]["net_cents"] == 5000
    assert rows[0]["held_cents"] == 0

    status, out, err = cli(
        site,
        "report",
        "reconciliation",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
    )
    assert status == 0, err
    assert "total net" in out and "still held" in out


def test_reconciliation_names_the_money_still_waiting_for_an_invoice(site: Path) -> None:
    """A cheque with nothing to pay yet shows in the net and in what is held."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    receive(site, invoice_id, "60.00")
    receive(site, invoice_id, "20.00")

    row = reconciliation(site, facility_id)[0]
    assert row["receipts_cents"] == 8000
    assert row["net_cents"] == 8000
    assert row["held_cents"] == 8000


def test_the_invoice_page_names_the_money_the_carrier_already_paid(site: Path) -> None:
    """An operator chasing a bill should see the cheque that would settle it."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "30.00")

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    shown = payload(out)
    assert shown["carrier_on_account_cents"] == 3000  # type: ignore[index]
    assert shown["outstanding_cents"] == 5000  # type: ignore[index]

    status, out, err = cli(site, "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert "held for this carrier" in out

    apply_to(site, receipt_id, invoice_id, "30.00")
    status, out, err = cli(site, "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert "held for this carrier" not in out


def test_settle_pays_a_bill_from_the_money_already_held(site: Path) -> None:
    """Two cheques that arrived before the bill settle it in one command."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    receive(site, invoice_id, "30.00")
    receive(site, invoice_id, "20.00")

    status, out, err = cli(site, "--json", "payment", "settle", "--invoice", invoice_id)
    assert status == 0, err
    settled = payload(out)
    assert settled["status"] == "paid"  # type: ignore[index]
    assert settled["outstanding_cents"] == 0  # type: ignore[index]
    amounts = sorted(row["amount_cents"] for row in settled["applied"])  # type: ignore[index]
    assert amounts == [2000, 3000]

    assert closing_balance(site, carrier_id) == 0
    status, out, err = cli(site, "--json", "payment", "unapplied")
    assert status == 0, err
    assert payload(out)["receipts"] == []  # type: ignore[index]


def receive_on_account(site: Path, carrier_id: str, facility_id: str, amount: str) -> str:
    """Record money that arrived before any bill existed."""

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
        amount,
        "--reference",
        "DEPOSIT-1",
    )
    assert status == 0, err
    return str(payload(out)["id"])  # type: ignore[index]


def test_money_can_arrive_before_any_bill_exists(site: Path) -> None:
    """A deposit is held on account, pays a bill when one appears, and can go back."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    receipt_id = receive_on_account(site, carrier_id, facility_id, "50.00")

    status, out, err = cli(site, "--json", "payment", "show", "--id", receipt_id)
    assert status == 0, err
    shown = payload(out)
    assert shown["invoice_id"] is None  # type: ignore[index]
    assert shown["unallocated_cents"] == 5000  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "unapplied")
    assert status == 0, err
    assert [row["id"] for row in payload(out)["receipts"]] == [receipt_id]  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "settle", "--invoice", invoice_id)
    assert status == 0, err
    assert payload(out)["status"] == "paid"  # type: ignore[index]

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert payload(out)["outstanding_cents"] == 0  # type: ignore[index]


def test_money_that_names_no_invoice_can_still_go_back(site: Path) -> None:
    """A deposit returned before any bill exists is a refund of no invoice."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
    receipt_id = receive_on_account(site, carrier_id, facility_id, "40.00")

    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "40.00",
        "--reason",
        "deposit returned",
    )
    assert status == 0, err
    assert payload(out)["invoice_id"] is None  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "unapplied")
    assert status == 0, err
    assert payload(out)["receipts"] == []  # type: ignore[index]

    cash = payload(
        cli(
            site,
            "--json",
            "report",
            "cash",
            "--facility",
            facility_id,
            "--start",
            "2026-01-01T00:00:00",
            "--end",
            LATE,
        )[1]
    )
    assert [row["kind"] for row in cash] == ["receipt", "refund"]  # type: ignore[index]
    status, out, err = cli(site, "--json", "money", "check")
    assert status == 0, err
    assert payload(out) == {"problems": 0, "findings": []}


def test_the_statement_shows_money_that_arrived_with_no_invoice(site: Path) -> None:
    """The carrier finds its deposit on the page, and the balance ignores it."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
    receive_on_account(site, carrier_id, facility_id, "40.00")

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
        LATE,
    )
    assert status == 0, err
    statement = payload(out)
    assert [memo["reference"] for memo in statement["memos"]] == ["DEPOSIT-1"]  # type: ignore[index]
    assert statement["memos"][0]["amount_cents"] == 4000  # type: ignore[index]
    # The deposit is a memo; the balance is the invoice nobody has paid yet.
    assert statement["closing_balance_cents"] == 5000  # type: ignore[index]
    assert statement["on_account_cents"] == 4000  # type: ignore[index]

    status, out, err = cli(
        site,
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
    )
    assert status == 0, err
    assert "RECEIVED, NOT AGAINST AN INVOICE" in out
    assert "money on account $40.00" in out


def test_the_refund_report_separates_account_money_from_invoice_money(site: Path) -> None:
    """One figure is a deposit going home; the other reopens a bill."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    deposit = receive_on_account(site, carrier_id, facility_id, "40.00")
    status, _out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        deposit,
        "--amount",
        "40.00",
        "--reason",
        "deposit returned",
    )
    assert status == 0, err

    applied = receive(site, invoice_id, "50.00")
    apply_to(site, applied, invoice_id, "50.00")
    status, _out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "overcharged",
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
        "2026-01-01T00:00:00",
        "--end",
        LATE,
    )
    assert status == 0, err
    row = payload(out)[0]  # type: ignore[index]
    assert row["carrier_id"] == carrier_id
    assert row["refunds"] == 2
    assert row["total_cents"] == 5000
    assert row["on_account_cents"] == 4000


def test_the_invoice_page_lists_the_money_it_sent_back(site: Path) -> None:
    """A carrier asking which payments went home is answered by the invoice page."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err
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
    )
    assert status == 0, err

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    shown = payload(out)
    assert [row["amount_cents"] for row in shown["refunds"]] == [2000]  # type: ignore[index]
    assert shown["refunds"][0]["reason"] == "overcharged"  # type: ignore[index]
    assert shown["refunded_cents"] == 2000  # type: ignore[index]

    status, out, err = cli(site, "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert "SENT BACK" in out


def test_an_invoice_with_no_refunds_prints_no_refund_table(site: Path) -> None:
    """Nothing to say is said by saying nothing."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert payload(out)["refunds"] == []  # type: ignore[index]
    status, out, err = cli(site, "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert "SENT BACK" not in out


def test_the_cash_report_can_be_asked_for_one_direction(site: Path) -> None:
    """Money in and money out are different questions, and the footer totals both."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
    deposit = receive_on_account(site, carrier_id, facility_id, "40.00")
    status, _out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        deposit,
        "--amount",
        "40.00",
        "--reason",
        "deposit returned",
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
        "2026-01-01T00:00:00",
        "--end",
        LATE,
        "--kind",
        "refund",
    )
    assert status == 0, err
    assert [row["kind"] for row in payload(out)] == ["refund"]  # type: ignore[index]

    status, out, err = cli(
        site,
        "--json",
        "report",
        "cash",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
        "--kind",
        "receipt",
    )
    assert status == 0, err
    assert [row["kind"] for row in payload(out)] == ["receipt"]  # type: ignore[index]

    status, out, err = cli(
        site,
        "report",
        "cash",
        "--facility",
        facility_id,
        "--start",
        "2026-01-01T00:00:00",
        "--end",
        LATE,
    )
    assert status == 0, err
    assert "net $0.00" in out


def test_the_reconciliation_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    """The month-end file says what the table says, totals included."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    receive(site, invoice_id, "30.00")
    page = tmp_path / "reconciliation.txt"

    status, _out, err = cli(
        site,
        "report",
        "reconciliation",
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
    assert "RECONCILIATION" in text
    assert carrier_id in text
    assert "Net for the period" in text
    assert "Still held on account" in text
    assert "$30.00" in text


def test_a_receipt_refund_keeps_its_own_date_and_names_only_the_receipt(site: Path) -> None:
    """The day the money went back is the day the operator gave, and no invoice is named.

    The receipt arrived against an invoice but the money was never applied to it, so the
    refund belongs to the receipt: naming the invoice would put a refund on a bill whose
    balance did not move, and would take the money out of the on-account column.
    """

    facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "60.00")

    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "10.00",
        "--reason",
        "sent back",
        "--refunded-at",
        "2026-03-04T09:00:00",
    )
    assert status == 0, err
    refund = payload(out)
    assert refund["refunded_at"].startswith("2026-03-04")  # type: ignore[index]
    assert refund["invoice_id"] is None  # type: ignore[index]
    assert refund["payment_id"] == receipt_id  # type: ignore[index]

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
    )
    assert status == 0, err
    summary = payload(out)
    assert summary[0]["on_account_cents"] == 1000  # type: ignore[index]
    assert summary[0]["total_cents"] == 1000  # type: ignore[index]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["refunds"] == []  # type: ignore[index]
    assert invoice["outstanding_cents"] == 5000  # type: ignore[index]


def test_a_refund_can_be_looked_at_before_it_goes_out(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt_id = receive(site, invoice_id, "60.00")

    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "10.00",
        "--reason",
        "overpaid",
        "--dry-run",
    )
    assert status == 0, err
    preview = payload(out)
    assert preview["dry_run"] is True  # type: ignore[index]
    assert preview["amount_cents"] == 1000  # type: ignore[index]
    assert preview["reason"] == "overpaid"  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "show", "--id", receipt_id)
    assert status == 0, err
    assert payload(out)["unallocated_cents"] == 6000  # type: ignore[index]

    status, out, err = cli(
        site,
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "999.00",
        "--reason",
        "too much",
        "--dry-run",
    )
    assert status != 0
    assert "more than" in err or "cannot" in err
