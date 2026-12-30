"""`money check` from the parser: a clean site says so, a broken row fails it."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def break_a_row(site: Path, statement: str, parameters: tuple[object, ...]) -> None:
    """Write a row no command would write, straight into the database file."""

    connection = sqlite3.connect(site)
    try:
        connection.execute(statement, parameters)
        connection.commit()
    finally:
        connection.close()


def test_a_site_that_used_the_commands_is_clean(site: Path) -> None:
    billable_site(site)

    status, out, err = cli(site, "money", "check")

    assert status == 0, err
    assert "agrees with the rules" in out


def test_a_clean_site_answers_in_json(site: Path) -> None:
    billable_site(site)

    status, out, err = cli(site, "--json", "money", "check")

    assert status == 0, err
    assert payload(out) == {"problems": 0, "findings": []}


def test_a_receipt_applied_beyond_its_amount_fails_the_check(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    _, out, _ = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "10.00"
    )
    receipt_id = json.loads(out)["id"]
    break_a_row(
        site,
        "INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at) "
        "VALUES ('pal_x', ?, ?, 2000, '2026-03-02T00:00:00Z')",
        (receipt_id, invoice_id),
    )

    status, out, _ = cli(site, "--json", "money", "check")

    assert status == 2
    codes = [finding["code"] for finding in json.loads(out)["findings"]]
    assert "receipt_over_allocated" in codes


def test_a_receipt_on_an_invoice_that_was_taken_back_fails_the_check(site: Path) -> None:
    """The command refuses this now, so the check is what catches a row that predates it."""

    _, _, invoice_id = billable_site(site)
    break_a_row(
        site,
        "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, reference, "
        "received_at, created_at) SELECT 'pay_x', facility_id, id, carrier_id, 1000, NULL, "
        "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z' FROM invoices WHERE id = ?",
        (invoice_id,),
    )
    break_a_row(site, "UPDATE invoices SET status = 'void' WHERE id = ?", (invoice_id,))

    status, out, _ = cli(site, "--json", "money", "check")

    assert status == 2
    codes = [finding["code"] for finding in json.loads(out)["findings"]]
    assert "receipt_on_a_closed_invoice" in codes


def test_a_credit_note_written_after_the_void_fails_the_check(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    cli(site, "invoice", "void", "--id", invoice_id)
    break_a_row(
        site,
        "INSERT INTO credit_notes (id, facility_id, invoice_id, carrier_id, number, "
        "amount_cents, reason, created_at) "
        "SELECT 'cre_after', facility_id, id, carrier_id, 'CN-NORTH-2026-09998', 500, "
        "'backfilled late', '2099-01-01T00:00:00Z' FROM invoices WHERE id = ?",
        (invoice_id,),
    )

    status, out, _ = cli(site, "--json", "money", "check")

    assert status == 2
    findings = json.loads(out)["findings"]
    codes = [finding["code"] for finding in findings]
    assert "credit_after_void" in codes
    after = [finding for finding in findings if finding["code"] == "credit_after_void"]
    assert after[0]["subject"] == "cre_after"
    assert "after invoice" in after[0]["detail"]


def test_a_credit_note_written_before_the_void_passes_the_check(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err
    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err

    status, out, _ = cli(site, "--json", "money", "check")

    codes = [finding["code"] for finding in json.loads(out)["findings"]]
    assert "credit_after_void" not in codes
    assert status == 0


def test_the_check_can_name_the_codes_it_reports(site: Path) -> None:
    billable_site(site)

    status, out, err = cli(site, "--json", "money", "check", "--codes")

    assert status == 0, err
    codes = payload(out)["codes"]  # type: ignore[index]
    assert "credit_after_void" in codes
    assert "receipt_over_allocated" in codes
    assert codes == sorted(set(codes), key=codes.index)


def test_the_check_can_be_narrowed_to_one_code(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    _, out, _ = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "10.00"
    )
    receipt_id = json.loads(out)["id"]
    break_a_row(
        site,
        "INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, created_at) "
        "VALUES ('pal_y', ?, ?, 2000, '2026-03-02T00:00:00Z')",
        (receipt_id, invoice_id),
    )

    status, out, _ = cli(site, "--json", "money", "check", "--code", "credit_after_void")
    assert status == 0
    assert payload(out) == {"problems": 0, "findings": []}

    status, out, _ = cli(site, "--json", "money", "check", "--code", "receipt_over_allocated")
    assert status == 2
    findings = payload(out)["findings"]  # type: ignore[index]
    assert [finding["code"] for finding in findings] == ["receipt_over_allocated"]


def test_an_unknown_code_is_refused(site: Path) -> None:
    billable_site(site)

    status, _out, err = cli(site, "money", "check", "--code", "not_a_code")

    assert status != 0
    assert "not_a_code is not a code the check reports" in err


def test_a_refund_with_no_source_fails_the_check(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    break_a_row(
        site,
        "INSERT INTO refunds (id, facility_id, carrier_id, amount_cents, reason, "
        "refunded_at, created_at) "
        "SELECT 'ref_x', facility_id, carrier_id, 500, 'nowhere', '2026-03-05T00:00:00Z', "
        "'2026-03-05T00:00:00Z' FROM invoices WHERE id = ?",
        (invoice_id,),
    )

    status, out, _ = cli(site, "--json", "money", "check")

    assert status == 2
    findings = json.loads(out)["findings"]
    codes = [finding["code"] for finding in findings]
    assert "refund_without_a_source" in codes
    orphan = [finding for finding in findings if finding["code"] == "refund_without_a_source"]
    assert orphan[0]["subject"] == "ref_x"
    assert "names neither an invoice nor a receipt" in orphan[0]["detail"]


def test_a_refund_that_names_its_receipt_passes_the_check(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "20.00"
    )
    assert status == 0, err
    receipt_id = json.loads(out)["id"]
    status, _, err = cli(
        site, "refund", "create", "--payment", receipt_id, "--amount", "20.00", "--reason", "back"
    )
    assert status == 0, err

    status, out, _ = cli(site, "--json", "money", "check")

    codes = [finding["code"] for finding in json.loads(out)["findings"]]
    assert "refund_without_a_source" not in codes
    assert status == 0


def test_a_refund_booked_under_another_carrier_fails_the_check(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site, "--json", "payment", "receive", "--invoice", invoice_id, "--amount", "20.00"
    )
    assert status == 0, err
    receipt_id = json.loads(out)["id"]
    status, out, err = cli(
        site,
        "--json",
        "refund",
        "create",
        "--payment",
        receipt_id,
        "--amount",
        "20.00",
        "--reason",
        "back",
    )
    assert status == 0, err
    refund_id = json.loads(out)["id"]
    other_carrier = json.loads(
        cli(site, "--json", "carrier", "add", "--code", "OTHER", "--name", "Other Haul")[1]
    )["id"]
    break_a_row(
        site,
        "UPDATE refunds SET carrier_id = ? WHERE id = ?",
        (other_carrier, refund_id),
    )

    status, out, _ = cli(site, "--json", "money", "check")

    assert status == 2
    findings = json.loads(out)["findings"]
    codes = [finding["code"] for finding in findings]
    assert "refund_from_another_account" in codes
    wrong = [finding for finding in findings if finding["code"] == "refund_from_another_account"]
    assert wrong[0]["subject"] == refund_id
    assert "against a receipt of" in wrong[0]["detail"]


def test_a_credit_note_with_the_wrong_tax_fails_the_check(site: Path) -> None:
    """A note carrying tax the bill never charged: the two documents would not net."""

    _, _, invoice_id = billable_site(site)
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
    break_a_row(site, "UPDATE credit_notes SET tax_cents = 70 WHERE id = ?", (note_id,))

    status, out, _ = cli(site, "--json", "money", "check", "--code", "credit_tax_mismatch")

    assert status == 2
    findings = payload(out)["findings"]  # type: ignore[index]
    assert findings[0]["subject"] == note_id
    assert "charges tax at 0 on that amount" in findings[0]["detail"]


def test_a_credit_note_with_its_own_tax_passes_the_check(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "5.00", "--reason", "late"
    )
    assert status == 0, err

    status, out, _ = cli(site, "--json", "money", "check")

    codes = [finding["code"] for finding in payload(out)["findings"]]  # type: ignore[index]
    assert "credit_tax_mismatch" not in codes
    assert status == 0


def test_credit_notes_beyond_the_bill_fail_the_check(site: Path) -> None:
    """Two notes that together exceed the invoice: the extra money has nowhere to sit."""

    _, _, invoice_id = billable_site(site)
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
    first = json.loads(out)["id"]
    break_a_row(
        site,
        "INSERT INTO credit_notes (id, facility_id, invoice_id, carrier_id, number, "
        "amount_cents, reason, created_at) "
        "SELECT 'cre_over', facility_id, id, carrier_id, 'CN-NORTH-2026-09997', 6000, "
        "'backfilled', '2026-03-02T00:00:00Z' FROM invoices WHERE id = ?",
        (invoice_id,),
    )

    status, out, _ = cli(site, "--json", "money", "check", "--code", "credits_beyond_invoice_total")

    assert status == 2
    findings = payload(out)["findings"]  # type: ignore[index]
    assert findings[0]["subject"] == invoice_id
    assert "carries 6500 of credit notes" in findings[0]["detail"]
    assert first


def test_a_bill_credited_exactly_to_zero_passes_the_check(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "50.00", "--reason", "all"
    )
    assert status == 0, err

    status, out, _ = cli(site, "--json", "money", "check")

    codes = [finding["code"] for finding in payload(out)["findings"]]  # type: ignore[index]
    assert "credits_beyond_invoice_total" not in codes
    assert status == 0


def test_the_check_can_count_its_findings_per_rule(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    break_a_row(
        site,
        "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, reference, "
        "received_at, created_at) SELECT 'pay_x', facility_id, id, carrier_id, 1000, NULL, "
        "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z' FROM invoices WHERE id = ?",
        (invoice_id,),
    )
    break_a_row(site, "UPDATE invoices SET status = 'void' WHERE id = ?", (invoice_id,))

    status, out, _err = cli(site, "--json", "money", "check", "--summary")

    assert status == 2
    summary = payload(out)  # type: ignore[index]
    assert summary["problems"] >= 1
    assert summary["codes"][0]["code"] == "receipt_on_a_closed_invoice"
    assert summary["codes"][0]["count"] >= 1


def test_a_clean_book_says_nothing_is_wrong(site: Path) -> None:
    billable_site(site)

    status, out, _err = cli(site, "money", "check", "--summary")

    assert status == 0
    assert "agrees with the rules" in out


def test_the_findings_can_be_written_as_a_sheet(site: Path, tmp_path: Path) -> None:
    _, _, invoice_id = billable_site(site)
    break_a_row(
        site,
        "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, reference, "
        "received_at, created_at) SELECT 'pay_x', facility_id, id, carrier_id, 1000, NULL, "
        "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z' FROM invoices WHERE id = ?",
        (invoice_id,),
    )
    break_a_row(site, "UPDATE invoices SET status = 'void' WHERE id = ?", (invoice_id,))
    sheet = tmp_path / "findings.txt"

    status, out, err = cli(site, "money", "check", "--out", str(sheet))

    assert status == 0, err
    written = sheet.read_text(encoding="utf-8")
    assert "MONEY CHECK" in written
    assert "receipt_on_a_closed_invoice" in written
    assert "Rules broken" in written
    assert "wrote the findings" in out
