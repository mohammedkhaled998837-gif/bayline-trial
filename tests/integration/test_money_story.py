"""One invoice, all the way through: billed, credited, disputed, paid, chased.

Every surface that shows money reads the same number, and this is the test that
holds them together. One invoice is run through the whole lifecycle through the
real CLI, and the statement, the reminder letter, the portfolio and the weekly
digest are all asked what is left. If two of them ever disagree, this fails.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration import cli_support as bayline_cli
from tests.integration.cli_support import (
    add_credit,
    aging_total,
    billable_site,
    cli,
    remind,
    statement_for,
)
from tests.support import payload

LATE = "2027-06-01T00:00:00"


def digest_at(site: Path, as_of: str = LATE) -> dict[str, object]:
    status, out, err = cli(site, "--json", "report", "digest", "--as-of", as_of)
    assert status == 0, err
    return payload(out)  # type: ignore[return-value]


def closing_balance(site: Path, carrier_id: str) -> int:
    status, out, err = statement_for(site, carrier_id, as_json=True)
    assert status == 0, err
    return int(payload(out)["closing_balance_cents"])  # type: ignore[index]


def accept_a_dispute(site: Path, invoice_id: str, credit: str) -> None:
    status, out, err = cli(
        site, "--json", "dispute", "open", "--invoice", invoice_id, "--reason", "door was late"
    )
    assert status == 0, err
    status, _, err = cli(
        site,
        "dispute",
        "accept",
        "--id",
        payload(out)["id"],
        "--credit",
        credit,
        "--note",
        "agreed",
    )
    assert status == 0, err


def test_one_invoice_through_every_money_surface(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    accept_a_dispute(site, invoice_id, "5.00")

    add_credit(site, invoice_id, "5.00")
    status, out, err = cli(
        site, "invoice", "pay", "--id", invoice_id, "--amount", "15.00", "--reference", "TRX-9"
    )
    assert status == 0, err
    assert "outstanding $25.00" in out

    assert closing_balance(site, carrier_id) == 2500

    portfolio = payload(cli(site, "--json", "report", "portfolio", "--as-of", LATE)[1])
    assert portfolio[0]["outstanding_cents"] == 2500
    assert portfolio[0]["overdue_cents"] == 2500

    digest = digest_at(site)
    assert digest["outstanding_cents"] == 2500
    assert digest["late_carriers"][0]["overdue_cents"] == 2500  # type: ignore[index]

    status, out, err = remind(site, facility_id, LATE, out=tmp_path, as_json=True)
    assert status == 0, err
    letter = payload(out)["letters"][0]  # type: ignore[index]
    assert letter["total_cents"] == 2500
    assert "$25.00" in Path(letter["path"]).read_text(encoding="utf-8")

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["total_cents"] == 5000
    assert invoice["status"] == "issued"


def test_the_last_instalment_closes_the_invoice_everywhere(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    status, out, err = cli(site, "invoice", "pay", "--id", invoice_id)
    assert status == 0, err
    assert "outstanding $0.00" in out

    digest = digest_at(site)
    assert digest["outstanding_cents"] == 0
    assert digest["late_carriers"] == []
    assert (
        payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])["status"] == "paid"
    )

    status, out, err = remind(site, facility_id, LATE, out=site.parent)
    assert status == 0, err
    assert "nothing overdue" in out


def test_a_voided_invoice_stops_owing_everywhere(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "5.00")

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err

    assert (
        payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])["status"] == "void"
    )
    assert (
        payload(cli(site, "--json", "report", "portfolio", "--as-of", LATE)[1])[0][
            "outstanding_cents"
        ]
        == 0
    )
    assert digest_at(site)["outstanding_cents"] == 0
    assert digest_at(site)["late_carriers"] == []
    status, out, err = remind(site, facility_id, LATE, out=tmp_path, as_json=True)
    assert status == 0, err
    assert payload(out)["letters"] == []
    # The charge and the credit that went with it cancel, so the account is even.
    assert closing_balance(site, carrier_id) == 0


def test_a_void_is_refused_once_money_was_applied(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "15.00")
    assert status == 0, err

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 1
    assert "1500 cents applied to it" in err


def test_the_exported_counter_agrees_with_the_money_screens(site: Path) -> None:
    _, carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "5.00")
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "15.00")
    assert status == 0, err

    status, out, err = cli(site, "--json", "metrics")
    assert status == 0, err

    assert payload(out)["outstanding_cents"] == 3000
    assert closing_balance(site, carrier_id) == 3000


def test_a_capped_contract_bills_the_cap_and_not_the_bands(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.add_contract(site, facility_id, carrier_id, cap="30.00")

    invoice_id = bayline_cli.issued_invoice(site, facility_id, carrier_id, door_id)

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["total_cents"] == 3000
    status, page, err = cli(site, "invoice", "document", "--id", invoice_id)
    assert status == 0, err
    assert "contract cap" in page


def test_a_credit_note_carries_the_tax_it_takes_off(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.add_contract(site, facility_id, carrier_id)
    invoice_id = bayline_cli.issued_invoice(site, facility_id, carrier_id, door_id, tax_bps="1400")

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["tax_cents"] == 700
    assert invoice["total_cents"] == 5700

    note = add_credit(site, invoice_id, "28.50", reason="door closed late")
    assert note["amount_cents"] == 2850
    assert note["tax_cents"] == 350
    assert note["net_cents"] == 2500

    status, page, err = cli(site, "invoice", "document", "--id", invoice_id)
    assert status == 0, err
    assert "net $25.00, tax $3.50" in page


def test_one_taxed_invoice_through_credit_and_payment(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.add_contract(site, facility_id, carrier_id)
    invoice_id = bayline_cli.issued_invoice(site, facility_id, carrier_id, door_id, tax_bps="1400")

    add_credit(site, invoice_id, "28.50")
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00")
    assert status == 0, err

    # 57.00 billed, 28.50 credited, 10.00 received: every surface says 18.50.
    assert closing_balance(site, carrier_id) == 1850
    assert (
        payload(cli(site, "--json", "report", "portfolio", "--as-of", LATE)[1])[0][
            "outstanding_cents"
        ]
        == 1850
    )
    assert digest_at(site)["outstanding_cents"] == 1850
    assert payload(cli(site, "--json", "metrics")[1])["outstanding_cents"] == 1850

    assert aging_total(site, facility_id) == 1850
    status, out, err = remind(site, facility_id, LATE, out=tmp_path, as_json=True)
    assert status == 0, err
    assert payload(out)["letters"][0]["total_cents"] == 1850


def test_the_commands_leave_books_that_pass_the_money_check(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.add_contract(site, facility_id, carrier_id)
    invoice_id = bayline_cli.issued_invoice(site, facility_id, carrier_id, door_id, tax_bps="1400")

    add_credit(site, invoice_id, "8.50")
    receipt = bayline_cli.receive(site, invoice_id, "60.00")
    status, _ = bayline_cli.allocate(site, receipt["id"], invoice_id, "20.00")
    assert status == 0
    assert remind(site, facility_id, LATE, out=tmp_path)[0] == 0

    status, out, _ = cli(site, "--json", "money", "check")

    assert status == 0, out
    assert payload(out)["problems"] == 0  # type: ignore[index]


def test_the_invoice_page_answers_with_what_is_left(site: Path) -> None:
    """Opening one invoice answers the question the reader has: what is still owed.

    The page is asked for its JSON because that is what the other surfaces read,
    and the three figures it prints are the same three the reports use: what was
    credited, what was received, and the balance that is left.
    """

    _, carrier_id, invoice_id = billable_site(site)
    total = int(
        payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])["total_cents"]
    )
    credited = 500
    received = 1000

    status, _, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "5.00",
        "--reason",
        "short load",
    )
    assert status == 0, err
    status, _, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "10.00"
    )
    assert status == 0, err
    receipt = payload(cli(site, "--json", "payment", "unapplied", "--carrier", carrier_id)[1])[
        "receipts"
    ][0]
    status, _, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt["id"],
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )
    assert status == 0, err

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    shown = payload(out)

    assert shown["credited_cents"] == credited
    assert shown["paid_cents"] == received
    assert shown["outstanding_cents"] == total - credited - received
    assert shown["outstanding_cents"] == aging_total(site, shown["facility_id"])


def test_the_carrier_filters_narrow_every_surface_the_same_way(site: Path) -> None:
    """One account's money, asked for by name on each surface that answers it.

    The filters are separate flags on separate commands, so this walks them
    together: the invoice list and the aging report answer for this carrier, and
    the balance on the row agrees with the aging total.
    """

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "invoice", "list", "--facility", facility_id, "--carrier", carrier_id
    )
    assert status == 0, err
    listed = payload(out)
    shown = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert [row["number"] for row in listed] == [shown["number"]]

    status, out, err = cli(
        site,
        "--json",
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--carrier",
        carrier_id,
    )
    assert status == 0, err
    aged = sum(bucket["total_cents"] for bucket in payload(out))

    assert listed[0]["outstanding_cents"] == aged


def test_a_receipt_a_credit_and_a_refused_void_leave_one_answer(site: Path) -> None:
    """A receipt, a credit note and a void attempt on one invoice, in that order.

    Each of the three changes what is owed, and each one is refused or accepted
    by a different command. The invoice page, the statement, the portfolio, the
    digest and the books check are all asked afterwards, and they answer with
    the same number or this fails.
    """

    _, carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "20.00")
    assert status == 0, err
    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert payload(out)["outstanding_cents"] == 3000  # type: ignore[index]

    add_credit(site, invoice_id, "30.00")

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    invoice = payload(out)
    assert invoice["status"] == "paid"  # type: ignore[index]
    assert invoice["outstanding_cents"] == 0  # type: ignore[index]
    assert invoice["credited_cents"] == 3000  # type: ignore[index]
    assert invoice["paid_cents"] == 2000  # type: ignore[index]

    status, _, _ = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 1, "a receipt on the invoice has to refuse the void"

    assert closing_balance(site, carrier_id) == 0
    assert (
        payload(cli(site, "--json", "report", "portfolio", "--as-of", LATE)[1])[0][
            "outstanding_cents"
        ]
        == 0
    )
    assert digest_at(site)["outstanding_cents"] == 0
    status, out, err = cli(site, "--json", "money", "check")
    assert status == 0, err
    assert payload(out) == {"problems": 0, "findings": []}


def test_a_void_leaves_a_receipt_that_paid_nothing_on_account(site: Path) -> None:
    """A cheque that only named the invoice did not pay it, so the void frees it.

    The rule used to be that any receipt naming the invoice refused the void, which
    stranded a carrier's money on a bill that could be taken back. What a void cannot
    survive is money actually applied, because that money was spent on the bill.
    """

    _, _, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "10.00"
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]

    status, out, err = cli(site, "--json", "invoice", "void", "--id", invoice_id)
    assert status == 0, err
    assert payload(out)["status"] == "void"  # type: ignore[index]

    status, out, err = cli(site, "--json", "payment", "show", "--id", receipt_id)
    assert status == 0, err
    shown = payload(out)
    assert shown["invoice_id"] is None  # type: ignore[index]
    assert shown["unallocated_cents"] == 1000  # type: ignore[index]
    status, out, err = cli(site, "--json", "money", "check")
    assert status == 0, err
    assert payload(out) == {"problems": 0, "findings": []}


def test_a_refund_moves_every_surface_the_way_the_money_went(site: Path, tmp_path: Path) -> None:
    """Invoice, receipt, refund: the balance, the statement and the cash report agree."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err

    status, out, err = cli(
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
    assert payload(out)["amount_cents"] == 1000  # type: ignore[index]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["paid_cents"] == 5000  # type: ignore[index]
    assert invoice["refunded_cents"] == 1000  # type: ignore[index]
    assert invoice["outstanding_cents"] == 1000  # type: ignore[index]

    assert closing_balance(site, carrier_id) == 1000
    assert aging_total(site, facility_id) == 1000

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


def test_the_exported_invoices_carry_the_refunded_money(site: Path, tmp_path: Path) -> None:
    """The spreadsheet an operator opens has to show the money that went back."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err
    status, _, err = cli(
        site,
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
    target = tmp_path / "invoices.csv"

    status, _, err = cli(
        site, "export", "invoices", "--facility", facility_id, "--out", str(target)
    )
    assert status == 0, err

    header, row = target.read_text(encoding="utf-8").splitlines()[:2]
    columns = header.split(",")
    values = dict(zip(columns, row.split(","), strict=True))
    assert values["refunded_cents"] == "1000"
    assert values["paid_cents"] == "5000"
    assert values["outstanding_cents"] == "1000"


def test_the_refund_report_names_the_carrier_and_the_total(site: Path) -> None:
    """One row per carrier, with how many refunds and what they came to."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "50.00")
    assert status == 0, err
    for amount in ("10.00", "5.00"):
        status, _, err = cli(
            site,
            "refund",
            "create",
            "--invoice",
            invoice_id,
            "--amount",
            amount,
            "--reason",
            "overcharged",
        )
        assert status == 0, err

    rows = payload(
        cli(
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
        )[1]
    )

    assert len(rows) == 1  # type: ignore[arg-type]
    assert rows[0]["carrier_id"] == carrier_id  # type: ignore[index]
    assert rows[0]["refunds"] == 2  # type: ignore[index]
    assert rows[0]["total_cents"] == 1500  # type: ignore[index]


def test_a_credit_note_can_be_taken_back_through_the_cli(site: Path) -> None:
    """The command, the invoice page and the books check agree after a reversal."""

    facility_id, carrier_id, invoice_id = billable_site(site)
    note = add_credit(site, invoice_id, "5.00")

    status, out, err = cli(
        site, "--json", "credit", "reverse", "--id", note["id"], "--reason", "raised by mistake"
    )
    assert status == 0, err
    assert payload(out)["reversed_at"] is not None  # type: ignore[index]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["credited_cents"] == 0  # type: ignore[index]
    assert invoice["outstanding_cents"] == 5000  # type: ignore[index]
    assert closing_balance(site, carrier_id) == 5000
    assert aging_total(site, facility_id) == 5000
    status, out, err = cli(site, "--json", "money", "check")
    assert status == 0, err
    assert payload(out) == {"problems": 0, "findings": []}


def test_money_applied_to_the_wrong_invoice_can_be_moved(site: Path) -> None:
    """The command, the two invoice pages and the books check after a take-back."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "30.00"
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]
    status, _, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        "30.00",
    )
    assert status == 0, err

    status, out, err = cli(
        site,
        "--json",
        "payment",
        "unapply",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "wrong invoice",
    )
    assert status == 0, err
    assert payload(out)["unallocated_cents"] == 1000  # type: ignore[index]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["paid_cents"] == 2000  # type: ignore[index]
    assert invoice["outstanding_cents"] == 3000  # type: ignore[index]
    assert closing_balance(site, carrier_id) == 3000
    status, out, err = cli(site, "--json", "money", "check")
    assert status == 0, err
    assert payload(out) == {"problems": 0, "findings": []}


def test_the_statement_counts_money_charged_to_invoices(site: Path) -> None:
    """A receipt that has not been applied to anything is money on account.

    The statement answers what the account owes, so it counts what was applied;
    the invoice page and the aging report count the same money, and a receipt
    waiting for an invoice is reported by `payment unapplied` instead.
    """

    facility_id, carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "10.00"
    )
    assert status == 0, err

    assert closing_balance(site, carrier_id) == 5000
    assert aging_total(site, facility_id) == 5000
    unapplied = payload(cli(site, "--json", "payment", "unapplied")[1])
    assert unapplied["receipts"][0]["unallocated_cents"] == 1000  # type: ignore[index]


def test_the_invoice_history_ends_where_the_invoice_page_ends(site: Path) -> None:
    """The trail and the page answer the same question, so they end at one number."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "5.00")
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "45.00")
    assert status == 0, err

    entries = payload(cli(site, "--json", "invoice", "history", "--id", invoice_id)[1])
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])

    assert [entry["kind"] for entry in entries] == ["issued", "credit", "receipt"]  # type: ignore[index]
    assert entries[-1]["balance_cents"] == invoice["outstanding_cents"]  # type: ignore[index]


def test_the_invoice_history_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    """A carrier asking why one invoice is still open gets a page, not a table."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    add_credit(site, invoice_id, "5.00")
    target = tmp_path / "history.txt"

    status, out, err = cli(site, "invoice", "history", "--id", invoice_id, "--out", str(target))

    assert status == 0, err
    assert "wrote the history" in out
    page = target.read_text(encoding="utf-8")
    assert "ACCOUNT HISTORY NORTH-2026-00001" in page
    assert "credit" in page
    assert "Still owed" in page
    assert "$45.00" in page
    assert Path(target).stat().st_mode & 0o777 == 0o600


def test_a_refund_names_exactly_one_of_an_invoice_or_a_receipt(site: Path) -> None:
    """Both or neither is a question the command refuses to guess at."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "60.00"
    )
    assert status == 0, err
    receipt_id = payload(out)["id"]  # type: ignore[index]

    for extra in ([], ["--invoice", invoice_id, "--payment", receipt_id]):
        status, out, err = cli(
            site,
            "--json",
            "refund",
            "create",
            *extra,
            "--amount",
            "1.00",
            "--reason",
            "unclear",
        )
        assert status != 0
        assert "exactly one of --invoice or --payment" in out + err


def test_a_reminder_can_be_written_for_one_carrier_only(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--carrier",
        carrier_id,
        "--out",
        str(tmp_path),
    )
    assert status == 0, err
    letters = payload(out)["letters"]  # type: ignore[index]
    assert len(letters) == 1
    assert letters[0]["carrier"] == "ACME"


def test_a_reminder_can_wait_for_the_bill_to_be_late_enough(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--min-days",
        "400",
        "--out",
        str(tmp_path),
    )
    assert status == 0, err
    assert payload(out)["letters"] == []  # type: ignore[index]

    status, out, err = cli(
        site,
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--min-days",
        "1",
        "--out",
        str(tmp_path),
    )
    assert status == 0, err
    assert "reminder" in out


def test_a_promise_holds_the_letter_and_still_counts_on_the_week(
    site: Path, tmp_path: Path
) -> None:
    """One promise, read on every surface that answers "what is late".

    The letter waits for the promised day, because the site said it would. The digest and the
    portfolio keep the money in their overdue figure, because it is the same money the aging
    report shows and the product cannot disagree with itself. The invoice page names the day
    the money is expected.
    """

    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "50.00",
        "--for",
        "2027-06-05",
        "--note",
        "the cheque clears",
    )
    assert status == 0, err
    promise_id = payload(out)["id"]

    digest = digest_at(site)
    assert digest["late_carriers"][0]["overdue_cents"] == 5000  # type: ignore[index]
    assert digest["promised_cents"] == 5000
    portfolio = payload(cli(site, "--json", "report", "portfolio", "--as-of", LATE)[1])
    assert portfolio[0]["overdue_cents"] == 5000

    letters = tmp_path / "letters"
    status, out, err = remind(site, facility_id, LATE, out=letters, as_json=True)
    assert status == 0, err
    assert payload(out)["letters"] == []  # type: ignore[index]

    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["promises"][0]["promised_for"] == "2027-06-05"  # type: ignore[index]

    status, _, err = cli(site, "invoice", "promise-keep", "--id", promise_id)
    assert status == 0, err
    status, out, err = remind(site, facility_id, LATE, out=letters, as_json=True)
    assert status == 0, err
    assert payload(out)["letters"][0]["total_cents"] == 5000  # type: ignore[index]
