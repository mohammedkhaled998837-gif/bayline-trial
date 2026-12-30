"""The money check: rows that break a rule the product promises.

The screens cannot disagree with each other, because they share one rule. What
they cannot see is a row that should never have been written: a receipt applied
twice, money on an invoice that was taken back, an invoice left open after it was
covered. Each test writes that row and expects the check to name it.
"""

from __future__ import annotations

from datetime import timedelta

from tests.support import MOMENT, billed_invoice, build_site

from bayline.services.carriers import create_carrier
from bayline.services.facilities import create_facility
from bayline.services.integrity import (
    ALLOCATION_ACROSS_CARRIERS,
    ALLOCATION_ACROSS_FACILITIES,
    ALLOCATION_ON_A_CLOSED_INVOICE,
    COVERED_INVOICE_STILL_OPEN,
    INVOICE_OVER_SETTLED,
    INVOICE_TOTAL_MISMATCH,
    OVER_ALLOCATED_RECEIPT,
    PAID_INVOICE_STILL_OWES,
    RECEIPT_ON_A_CLOSED_INVOICE,
    RECEIPT_ON_ANOTHER_CARRIERS_INVOICE,
    REFUND_BEFORE_THE_RECEIPT,
    REFUND_BEYOND_HELD,
    REFUND_ON_A_CLOSED_INVOICE,
    STATEMENT_DRIFT,
    WRITE_OFF_AFTER_VOID,
    WRITE_OFF_BEYOND_THE_BALANCE,
    check_money,
)
from bayline.services.integrity_codes import (
    CREDITS_BEYOND_TOTAL,
    PROMISE_AFTER_VOID,
    PROMISE_BEYOND_THE_BALANCE,
    PROMISE_OPEN_TWICE,
)
from bayline.services.invoicing import void_invoice
from bayline.services.payments import allocate_payment, receive_payment, record_payment
from bayline.store.db import Database


def _plant_allocation(
    database: Database, *, receipt_id: str, invoice_id: str, amount_cents: int
) -> None:
    """Write an allocation no command would write, the way a bad release might."""

    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payment_allocations (id, payment_id, invoice_id, amount_cents, "
            "created_at) VALUES ('pal_x', ?, ?, ?, '2026-03-02T00:00:00Z')",
            (receipt_id, invoice_id, amount_cents),
        )


def test_a_site_that_only_used_the_commands_is_clean(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="10.00", actor="amira", moment=MOMENT)

    assert check_money(database) == []


def test_an_invoice_marked_paid_that_still_owes_is_named(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    with database.transaction() as connection:
        connection.execute("DELETE FROM payment_allocations WHERE invoice_id = ?", (invoice.id,))

    codes = [problem.code for problem in check_money(database)]

    assert PAID_INVOICE_STILL_OWES in codes


def test_money_on_a_voided_invoice_is_named(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="10.00", actor="amira", moment=MOMENT)
    # The command refuses a void once money arrived, so the bad state is planted.
    with database.transaction() as connection:
        connection.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (invoice.id,))
    _plant_allocation(database, receipt_id=receipt.id, invoice_id=invoice.id, amount_cents=1000)

    codes = [problem.code for problem in check_money(database)]

    assert ALLOCATION_ON_A_CLOSED_INVOICE in codes
    assert RECEIPT_ON_A_CLOSED_INVOICE in codes


def test_a_receipt_applied_beyond_its_amount_is_named(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="10.00", actor="amira", moment=MOMENT)
    _plant_allocation(database, receipt_id=receipt.id, invoice_id=invoice.id, amount_cents=2000)

    codes = [problem.code for problem in check_money(database)]

    assert OVER_ALLOCATED_RECEIPT in codes


def test_an_invoice_covered_but_still_open_is_named(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    _plant_allocation(database, receipt_id=receipt.id, invoice_id=invoice.id, amount_cents=5000)

    codes = [problem.code for problem in check_money(database)]

    assert COVERED_INVOICE_STILL_OPEN in codes


def test_an_allocation_that_closes_the_invoice_leaves_nothing_to_report(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    assert check_money(database) == []


def test_an_invoice_settled_beyond_its_total_is_named(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="80.00", actor="amira", moment=MOMENT)
    _plant_allocation(database, receipt_id=receipt.id, invoice_id=invoice.id, amount_cents=8000)

    codes = [problem.code for problem in check_money(database)]

    assert INVOICE_OVER_SETTLED in codes


def test_a_refund_on_a_void_invoice_is_named(database: Database) -> None:
    """The command refuses it, so the check is what catches a planted row."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, reason, "
            "refunded_at, created_at) VALUES ('ref_x', ?, ?, ?, 500, 'planted', "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )
        connection.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (invoice.id,))

    codes = [problem.code for problem in check_money(database)]

    assert REFUND_ON_A_CLOSED_INVOICE in codes


def test_a_receipt_applied_to_another_carriers_invoice_is_named(database: Database) -> None:
    """A cheque from one carrier cannot settle another carrier's bill."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    other = create_carrier(
        database, code="OTHER", name="Other Carrier", actor="amira", moment=MOMENT
    )
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_x', ?, ?, ?, 1000, NULL, "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, other.id),
        )
    _plant_allocation(database, receipt_id="pay_x", invoice_id=invoice.id, amount_cents=1000)

    codes = [problem.code for problem in check_money(database)]

    assert ALLOCATION_ACROSS_CARRIERS in codes


def test_a_receipt_recorded_on_another_carriers_invoice_is_named(database: Database) -> None:
    """The cheque and the bill must belong to the same carrier, before any allocation."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    other = create_carrier(
        database, code="OTHER", name="Other Carrier", actor="amira", moment=MOMENT
    )
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_y', ?, ?, ?, 1000, NULL, "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, other.id),
        )

    problems = check_money(database)

    assert RECEIPT_ON_ANOTHER_CARRIERS_INVOICE in [problem.code for problem in problems]
    named = next(
        problem for problem in problems if problem.code == RECEIPT_ON_ANOTHER_CARRIERS_INVOICE
    )
    assert named.subject == "pay_y"
    assert invoice.number in named.detail


def test_money_sent_back_twice_from_one_receipt_is_named(database: Database) -> None:
    """A receipt of 10 that paid 10 and refunded 5 sent out money it never held."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_z', ?, ?, ?, 1000, NULL, "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )
        connection.execute(
            "INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reason, refunded_at, created_at, payment_id) VALUES ('ref_z', ?, ?, ?, 500, "
            "'sent back', '2026-03-03T00:00:00Z', '2026-03-03T00:00:00Z', 'pay_z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )
    _plant_allocation(database, receipt_id="pay_z", invoice_id=invoice.id, amount_cents=1000)

    problems = check_money(database)

    assert REFUND_BEYOND_HELD in [problem.code for problem in problems]
    named = next(problem for problem in problems if problem.code == REFUND_BEYOND_HELD)
    assert named.subject == "pay_z"
    assert "1000 cents" in named.detail


def test_money_received_at_one_site_applied_to_another_is_named(database: Database) -> None:
    """Two sites settle their own accounts; a cheque at one does not pay the other."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    other = create_facility(
        database,
        code="SOUTH",
        name="South Yard",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=MOMENT,
    )
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_site', ?, ?, ?, 1000, NULL, "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (other.id, invoice.id, invoice.carrier_id),
        )
    _plant_allocation(database, receipt_id="pay_site", invoice_id=invoice.id, amount_cents=1000)

    problems = check_money(database)

    assert ALLOCATION_ACROSS_FACILITIES in [problem.code for problem in problems]
    named = next(problem for problem in problems if problem.code == ALLOCATION_ACROSS_FACILITIES)
    assert named.subject == "pal_x"
    assert invoice.number in named.detail


def test_an_allocation_at_the_sites_own_account_is_not_named(database: Database) -> None:
    """The ordinary case stays quiet: money received where the bill was raised."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount=invoice.total_cents, actor="amira", moment=MOMENT
    )
    allocate_payment(
        database, receipt.id, invoice.id, amount=invoice.total_cents, actor="amira", moment=MOMENT
    )

    assert check_money(database) == []


def test_a_statement_that_does_not_match_the_invoices_is_named(database: Database) -> None:
    """The page sent to the carrier and the invoice pages must end on one number.

    A refund left on an invoice that was taken back is the case that breaks it: the
    statement still counts the money going out, and a void invoice owes nothing.
    """

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    void_invoice(database, invoice.id, actor="amira", moment=MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reason, refunded_at, created_at, payment_id) VALUES ('ref_drift', ?, ?, ?, "
            "500, 'stray', '2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z', NULL)",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    problems = check_money(database)

    assert STATEMENT_DRIFT in [problem.code for problem in problems]
    named = next(problem for problem in problems if problem.code == STATEMENT_DRIFT)
    assert named.subject == invoice.carrier_id
    assert "statement closes at" in named.detail


def test_a_clean_account_is_not_named_for_drift(database: Database) -> None:
    """The ordinary account agrees with itself and stays quiet."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(database, invoice.id, amount=1000, actor="amira", moment=MOMENT)

    assert [problem.code for problem in check_money(database)] == []


def test_an_invoice_whose_total_is_not_its_parts_is_named(database: Database) -> None:
    """A bill that prints one total and demands another is a hand repair, not a command."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "UPDATE invoices SET total_cents = total_cents + 500 WHERE id = ?", (invoice.id,)
        )

    codes = [problem.code for problem in check_money(database)]

    assert INVOICE_TOTAL_MISMATCH in codes


def test_money_sent_back_before_it_arrived_is_named(database: Database) -> None:
    """A refund dated before its receipt turns a month's cash negative for no reason."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database,
        invoice.id,
        amount="10.00",
        actor="amira",
        moment=MOMENT,
        received_at=MOMENT - timedelta(days=3),
    )
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, reason, "
            "refunded_at, created_at, payment_id) VALUES ('ref_x', ?, ?, ?, 500, 'back', "
            "'2026-02-25T00:00:00Z', '2026-02-25T00:00:00Z', ?)",
            (invoice.facility_id, invoice.id, invoice.carrier_id, receipt.id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert REFUND_BEFORE_THE_RECEIPT in codes


def test_an_invoice_written_off_beyond_its_balance_is_named(database: Database) -> None:
    """Writing off more than was owed invents a loss the site never had."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO write_offs (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reason, written_at, created_at) VALUES ('wrf_x', ?, ?, ?, 9000, 'gone', "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert WRITE_OFF_BEYOND_THE_BALANCE in codes


def test_a_write_off_on_a_void_invoice_is_named(database: Database) -> None:
    """A void bill was never charged, so there is no debt to give up on."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (invoice.id,))
        connection.execute(
            "INSERT INTO write_offs (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reason, written_at, created_at) VALUES ('wrf_y', ?, ?, ?, 1000, 'gone', "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert WRITE_OFF_AFTER_VOID in codes


def test_promises_beyond_the_balance_are_named(database: Database) -> None:
    """Two promises that add up to more than the bill say the site expects money it never billed."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        for identifier, amount in (("prm_x", 4000), ("prm_y", 4000)):
            connection.execute(
                "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
                "promised_for, note, created_at) VALUES (?, ?, ?, ?, ?, '2026-04-01', '', "
                "'2026-03-02T00:00:00Z')",
                (identifier, invoice.facility_id, invoice.id, invoice.carrier_id, amount),
            )

    codes = [problem.code for problem in check_money(database)]

    assert PROMISE_BEYOND_THE_BALANCE in codes


def test_an_open_promise_on_a_void_invoice_is_named(database: Database) -> None:
    """A void bill carries no debt, so there is nothing to promise against."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute("UPDATE invoices SET status = 'void' WHERE id = ?", (invoice.id,))
        connection.execute(
            "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "promised_for, note, created_at) VALUES ('prm_z', ?, ?, ?, 1000, '2026-04-01', '', "
            "'2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert PROMISE_AFTER_VOID in codes


def test_a_kept_promise_beyond_the_balance_is_left_alone(database: Database) -> None:
    """A promise that was kept is history: the money arrived and the balance is the receipt's."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "promised_for, note, created_at, kept_at) VALUES ('prm_k', ?, ?, ?, 9000, "
            "'2026-04-01', '', '2026-03-02T00:00:00Z', '2026-03-03T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert PROMISE_BEYOND_THE_BALANCE not in codes


def test_two_open_promises_on_one_bill_are_named(database: Database) -> None:
    """Two days to wait for on one invoice leave the collector no day to trust."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        for identifier, day in (("prm_p", "2026-04-01"), ("prm_q", "2026-04-20")):
            connection.execute(
                "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
                "promised_for, note, created_at) VALUES (?, ?, ?, ?, 1000, ?, '', "
                "'2026-03-02T00:00:00Z')",
                (identifier, invoice.facility_id, invoice.id, invoice.carrier_id, day),
            )

    codes = [problem.code for problem in check_money(database)]

    assert PROMISE_OPEN_TWICE in codes


def test_credits_beyond_what_is_left_after_a_write_off_are_named(database: Database) -> None:
    """The written-off part of a bill is not there to credit, so a note over it is a finding."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO write_offs (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reason, written_at, created_at) VALUES ('wrf_c', ?, ?, ?, 2000, 'gone', "
            "'2026-03-02T00:00:00Z', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )
        connection.execute(
            "INSERT INTO credit_notes (id, facility_id, invoice_id, carrier_id, number, "
            "amount_cents, tax_cents, reason, created_at) VALUES ('crn_c', ?, ?, ?, "
            "'NORTH-2026-00099', 4000, 0, 'late door', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert CREDITS_BEYOND_TOTAL in codes


def test_a_promise_the_bill_shrank_under_is_not_a_finding(database: Database) -> None:
    """A carrier paying early, or a credit, leaves the promise asking for less than it says.

    That is the promise working, not the books disagreeing, so the check reads the bill's own
    total rather than the balance it happens to have today.
    """

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO promises (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "promised_for, note, created_at) VALUES ('prm_s', ?, ?, ?, 5000, '2026-04-01', '', "
            "'2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )
        connection.execute(
            "INSERT INTO credit_notes (id, facility_id, invoice_id, carrier_id, number, "
            "amount_cents, tax_cents, reason, created_at) VALUES ('crn_s', ?, ?, ?, "
            "'NORTH-2026-00098', 3000, 0, 'late door', '2026-03-02T00:00:00Z')",
            (invoice.facility_id, invoice.id, invoice.carrier_id),
        )

    codes = [problem.code for problem in check_money(database)]

    assert PROMISE_BEYOND_THE_BALANCE not in codes
