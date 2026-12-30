"""A carrier's statement: the balance after every movement, and the period rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from tests.support import (
    billed_invoice,
    book_live_visit,
    build_site,
    sample_carrier,
    sample_credit,
    sample_invoice,
    sample_payment,
    sample_refund,
)

from bayline.domain.documents import render_statement
from bayline.domain.documents_layout import WIDTH
from bayline.domain.statements import (
    Statement,
    StatementLine,
    build_statement,
)
from bayline.domain.statements_periods import (
    statement_months,
    statement_weeks,
)
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.invoicing import draft_invoice, issue_invoice
from bayline.services.payments import allocate_payment, receive_payment, record_payment
from bayline.services.reports import held_report
from bayline.services.statements import carrier_statement, held
from bayline.store import repositories
from bayline.store.db import Database

START = datetime(2026, 3, 1, tzinfo=timezone.utc)
END = datetime(2026, 4, 1, tzinfo=timezone.utc)
MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def test_a_statement_opens_with_what_happened_before_it() -> None:
    earlier = sample_invoice(id="inv_0", issued_at=START - timedelta(days=5))

    statement = build_statement(
        carrier_id="car_1",
        invoices=[earlier],
        notes=[],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
    )

    assert statement.opening_balance_cents == 5000
    assert statement.lines == ()
    assert statement.closing_balance_cents == 5000


def test_an_invoice_in_the_period_raises_the_balance() -> None:
    statement = build_statement(
        carrier_id="car_1",
        invoices=[sample_invoice()],
        notes=[],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
    )

    assert [line.kind for line in statement.lines] == ["invoice"]
    assert statement.lines[0].amount_cents == 5000
    assert statement.closing_balance_cents == 5000


def test_a_credit_note_lowers_the_balance() -> None:
    statement = build_statement(
        carrier_id="car_1",
        invoices=[sample_invoice()],
        notes=[sample_credit()],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
    )

    assert [line.kind for line in statement.lines] == ["invoice", "credit"]
    assert statement.lines[1].amount_cents == -1000
    assert statement.closing_balance_cents == 4000


def test_a_payment_settles_what_the_credits_left() -> None:
    receipt = sample_payment(amount_cents=4000, received_at=MOMENT + timedelta(days=10))

    statement = build_statement(
        carrier_id="car_1",
        invoices=[sample_invoice()],
        notes=[sample_credit()],
        receipts=[receipt],
        refunds=[],
        start=START,
        end=END,
    )

    assert [line.kind for line in statement.lines] == ["invoice", "credit", "payment"]
    assert statement.lines[-1].amount_cents == -4000
    assert statement.closing_balance_cents == 0


def test_a_movement_after_the_period_is_left_out() -> None:
    late = sample_invoice(id="inv_2", issued_at=END + timedelta(days=1))

    statement = build_statement(
        carrier_id="car_1", invoices=[late], notes=[], receipts=[], refunds=[], start=START, end=END
    )

    assert statement.lines == ()
    assert statement.opening_balance_cents == 0


def test_an_unissued_invoice_is_not_a_movement() -> None:
    draft = sample_invoice(issued_at=None)

    statement = build_statement(
        carrier_id="car_1",
        invoices=[draft],
        notes=[],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
    )

    assert statement.lines == ()


def test_the_service_reads_a_real_carrier(database: Database) -> None:
    site = build_site(database, MOMENT)
    book_live_visit(database, site, MOMENT, hours=26)
    invoice = draft_invoice(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        period_start=START,
        period_end=END,
        actor="amira",
        moment=MOMENT,
    )
    issue_invoice(database, invoice.id, actor="amira", moment=MOMENT)

    statement = carrier_statement(
        database, site["carrier"], start=START, end=END + timedelta(days=60)
    )

    assert statement.carrier_id == site["carrier"]
    assert statement.closing_balance_cents == 5000


def test_the_service_counts_a_credit_and_a_payment(database: Database) -> None:
    site = build_site(database, MOMENT)
    book_live_visit(database, site, MOMENT, hours=26)
    invoice = draft_invoice(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        period_start=START,
        period_end=END,
        actor="amira",
        moment=MOMENT,
    )
    issued = issue_invoice(database, invoice.id, actor="amira", moment=MOMENT)
    issue_credit_note(
        database,
        issued.id,
        amount="10.00",
        reason="goodwill",
        actor="amira",
        moment=MOMENT + timedelta(days=1),
    )
    record_payment(
        database,
        issued.id,
        amount="40.00",
        reference="TRX-9",
        actor="amira",
        moment=MOMENT + timedelta(days=5),
    )

    statement = carrier_statement(
        database, site["carrier"], start=START, end=END + timedelta(days=60)
    )

    assert [line.kind for line in statement.lines] == ["invoice", "credit", "payment"]
    assert statement.closing_balance_cents == 0


def test_a_carrier_with_no_history_gets_an_empty_statement(database: Database) -> None:
    site = build_site(database, MOMENT)

    statement = carrier_statement(database, site["carrier"], start=START, end=END)

    assert statement.lines == ()
    assert statement.closing_balance_cents == 0


def test_the_statement_needs_a_real_carrier(database: Database) -> None:
    from bayline.errors import NotFoundError

    with pytest.raises(NotFoundError):
        carrier_statement(database, "car_missing", start=START, end=END)


def _letter(database: Database, carrier_id: str) -> str:
    statement = carrier_statement(database, carrier_id, start=START, end=END)
    return render_statement(
        statement,
        carrier=repositories.carriers.get(database, carrier_id),
        zone="Africa/Cairo",
        start=START,
        end=END,
    )


def test_the_letter_names_the_carrier_and_the_period(database: Database) -> None:
    site = build_site(database, MOMENT)

    page = _letter(database, site["carrier"])

    assert "STATEMENT ACME" in page
    assert "Acme" in page
    assert "2026-03-01 to 2026-04-01" in page


def test_the_letter_opens_and_closes_with_a_balance(database: Database) -> None:
    site = build_site(database, MOMENT)

    page = _letter(database, site["carrier"])

    assert "Opening balance" in page
    assert "Closing balance" in page


def test_every_movement_is_one_line_with_its_reference(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    record_payment(
        database, invoice.id, amount="20.00", reference="TRX-9", actor="amira", moment=MOMENT
    )

    page = _letter(database, site["carrier"])

    assert "invoice NORTH-2026-00001" in page
    assert "payment TRX-9" in page
    assert "$50.00" in page
    assert "$20.00" in page


def test_the_letter_fits_the_page_width() -> None:
    statement = build_statement(
        carrier_id="car_1",
        invoices=[sample_invoice()],
        notes=[sample_credit()],
        receipts=[sample_payment()],
        refunds=[],
        start=START,
        end=END,
    )

    page = render_statement(
        statement,
        carrier=sample_carrier(),
        zone="Africa/Cairo",
        start=START,
        end=END,
    )

    assert all(len(line) <= WIDTH for line in page.splitlines())
    assert all(line == line.rstrip() for line in page.splitlines())


def test_a_refund_raises_the_balance_again() -> None:
    """Money that went back out is owed again, so the statement shows it as its own line."""

    statement = build_statement(
        carrier_id="car_1",
        invoices=[sample_invoice()],
        notes=[],
        receipts=[sample_payment()],
        refunds=[sample_refund()],
        start=START,
        end=END,
    )

    assert [line.kind for line in statement.lines] == ["invoice", "refund", "payment"]
    assert statement.lines[1].amount_cents == 1000
    assert statement.closing_balance_cents == 5000 + 1000 - 1500


def test_a_reversed_credit_shows_both_lines_and_nets_out() -> None:
    """The note was sent, so the page shows it and the reversal that took it back."""

    note = sample_credit()
    reversed_note = replace(note, reversed_at=MOMENT + timedelta(days=2))

    statement = build_statement(
        carrier_id="car_1",
        invoices=[sample_invoice()],
        notes=[reversed_note],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
    )

    assert [line.kind for line in statement.lines] == ["invoice", "credit", "reversal"]
    assert statement.closing_balance_cents == 5000


def test_the_letter_names_money_on_account_beside_the_balance(database: Database) -> None:
    """A carrier that overpaid reads what is held, and it is never added to the balance."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database,
        invoice.id,
        amount=invoice.total_cents + 2500,
        actor="amira",
        moment=MOMENT,
    )
    allocate_payment(
        database,
        receipt.id,
        invoice.id,
        amount=invoice.total_cents,
        actor="amira",
        moment=MOMENT,
    )

    letter = _letter(database, invoice.carrier_id)

    assert "Money on account (not in the balance)" in letter
    assert "$25.00" in letter
    statement = carrier_statement(database, invoice.carrier_id, start=START, end=END)
    assert statement.on_account_cents == 2500
    assert statement.closing_balance_cents == 0


def test_the_letter_says_nothing_about_money_on_account_when_there_is_none(
    database: Database,
) -> None:
    """A page without a holding does not carry an empty line about one."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    letter = _letter(database, invoice.carrier_id)

    assert "Money on account" not in letter


def test_a_receipt_with_no_invoice_is_a_memo_and_never_a_line() -> None:
    """The page shows the cheque; the balance does not count it."""

    invoice = sample_invoice(id="inv_1", issued_at=START + timedelta(days=1))
    held = sample_payment(
        id="pay_held",
        invoice_id=None,
        received_at=START + timedelta(days=2),
        reference="DEP-1",
        amount_cents=2500,
    )

    statement = build_statement(
        carrier_id="car_1",
        invoices=[invoice],
        notes=[],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
        on_account_cents=2500,
        held=[held],
    )

    assert [line.kind for line in statement.lines] == ["invoice"]
    assert [memo.reference for memo in statement.memos] == ["DEP-1"]
    assert statement.memos[0].amount_cents == 2500
    assert statement.closing_balance_cents == invoice.total_cents


def test_a_memo_outside_the_period_is_not_printed() -> None:
    """A cheque that arrived before the window is the closing holding's business, not a memo."""

    invoice = sample_invoice(id="inv_1", issued_at=START + timedelta(days=1))
    earlier = sample_payment(id="pay_old", invoice_id=None, received_at=START - timedelta(days=9))

    statement = build_statement(
        carrier_id="car_1",
        invoices=[invoice],
        notes=[],
        receipts=[],
        refunds=[],
        start=START,
        end=END,
        held=[earlier],
    )

    assert statement.memos == ()


def _line(**changes: object) -> StatementLine:
    base: dict[str, object] = {
        "occurred_at": MOMENT,
        "kind": "invoice",
        "reference": "NORTH-2026-00001",
        "invoice_id": "inv_1",
        "amount_cents": 5000,
        "balance_cents": 5000,
    }
    base.update(changes)
    return StatementLine(**base)  # type: ignore[arg-type]


def _statement(*lines: StatementLine, opening: int = 0) -> Statement:
    return Statement(carrier_id="car_1", opening_balance_cents=opening, lines=tuple(lines))


def test_a_statement_cut_into_weeks_keeps_its_own_balances() -> None:
    statement = _statement(
        _line(occurred_at=datetime(2026, 3, 2, 9, tzinfo=timezone.utc)),
        _line(
            occurred_at=datetime(2026, 3, 4, 9, tzinfo=timezone.utc),
            kind="payment",
            amount_cents=-2000,
            balance_cents=3000,
        ),
        _line(
            occurred_at=datetime(2026, 3, 10, 9, tzinfo=timezone.utc),
            kind="credit",
            amount_cents=-500,
            balance_cents=2500,
        ),
    )

    weeks = statement_weeks(statement, "UTC")

    assert [
        (week.week_start.isoformat(), week.net_cents, week.closing_balance_cents) for week in weeks
    ] == [("2026-03-02", 3000, 3000), ("2026-03-09", -500, 2500)]
    assert weeks[0].billed_cents == 5000
    assert weeks[0].paid_cents == 2000
    assert weeks[1].credited_cents == 500
    assert weeks[1].opening_balance_cents == 3000


def test_the_last_week_ends_on_the_statement_balance() -> None:
    statement = _statement(
        _line(occurred_at=datetime(2026, 3, 2, 9, tzinfo=timezone.utc)),
        _line(
            occurred_at=datetime(2026, 3, 20, 9, tzinfo=timezone.utc),
            kind="refund",
            amount_cents=700,
            balance_cents=5700,
        ),
    )

    weeks = statement_weeks(statement, "UTC")

    assert weeks[-1].closing_balance_cents == statement.closing_balance_cents
    assert weeks[-1].refunded_cents == 700


def test_a_statement_cut_into_months_keeps_its_own_balances() -> None:
    statement = _statement(
        _line(occurred_at=datetime(2026, 3, 2, 9, tzinfo=timezone.utc)),
        _line(
            occurred_at=datetime(2026, 3, 31, 9, tzinfo=timezone.utc),
            kind="payment",
            amount_cents=-2000,
            balance_cents=3000,
        ),
        _line(
            occurred_at=datetime(2026, 4, 1, 9, tzinfo=timezone.utc),
            kind="credit",
            amount_cents=-500,
            balance_cents=2500,
        ),
    )

    months = statement_months(statement, "UTC")

    assert [
        (month.month_start.isoformat(), month.net_cents, month.closing_balance_cents)
        for month in months
    ] == [("2026-03-01", 3000, 3000), ("2026-04-01", -500, 2500)]
    assert months[0].billed_cents == 5000
    assert months[0].paid_cents == 2000
    assert months[1].credited_cents == 500
    assert months[1].opening_balance_cents == 3000


def test_the_months_of_a_statement_add_up_to_its_weeks() -> None:
    statement = _statement(
        _line(occurred_at=datetime(2026, 3, 2, 9, tzinfo=timezone.utc)),
        _line(
            occurred_at=datetime(2026, 3, 31, 23, 30, tzinfo=timezone.utc),
            kind="payment",
            amount_cents=-2000,
            balance_cents=3000,
        ),
        _line(
            occurred_at=datetime(2026, 4, 1, 0, 30, tzinfo=timezone.utc),
            kind="refund",
            amount_cents=700,
            balance_cents=3700,
        ),
    )

    weeks = statement_weeks(statement, "UTC")
    months = statement_months(statement, "UTC")

    assert sum(week.net_cents for week in weeks) == sum(month.net_cents for month in months)
    assert sum(week.billed_cents for week in weeks) == sum(month.billed_cents for month in months)
    assert sum(week.paid_cents for week in weeks) == sum(month.paid_cents for month in months)
    assert months[-1].closing_balance_cents == statement.closing_balance_cents


def test_a_statement_month_is_cut_in_the_site_clock() -> None:
    statement = _statement(
        _line(occurred_at=datetime(2026, 3, 31, 23, 30, tzinfo=timezone.utc)),
    )

    months = statement_months(statement, "Asia/Tokyo")

    assert [month.month_start.isoformat() for month in months] == ["2026-04-01"]


def test_the_statement_holding_is_the_held_report_total(database: Database) -> None:
    """One reader for "what a receipt still holds", read by the statement and the report.

    The statement used to recompute the remainder itself. It reads `unapplied_receipts` now,
    so the balance line on a carrier's statement and the held report cannot disagree.
    """

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount="120.00", reference="CHQ-2", actor="amira", moment=MOMENT
    )
    allocate_payment(database, receipt.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    facility = repositories.facilities.get(database, site["facility"])
    statement_held = held(database, [facility])
    report_total = sum(row.held_cents for row in held_report(database, as_of=MOMENT))

    assert statement_held == report_total == 7000
