"""Payments: instalments, the ceiling, and the invoice closing when it is covered."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import (
    billed_invoice,
    book_live_visit,
    build_site,
    draft_for_site,
)

from bayline.domain.invoicing import outstanding_cents as domain_outstanding
from bayline.domain.payments import (
    Payment,
    arrival,
    draft_allocation,
    draft_payment,
    positive_cents,
    received_within,
    unallocated_cents,
)
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.billing import outstanding_cents, outstanding_for
from bayline.services.carriers import create_carrier
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.exchange_export import (
    export_invoices,
)
from bayline.services.integrity import check_money
from bayline.services.invoicing import issue_invoice, void_invoice
from bayline.services.metrics import site_metrics
from bayline.services.payments import (
    allocate_payment,
    allocations_for_payment,
    payments_for_invoice,
    receive_on_account,
    receive_payment,
    record_payment,
    spread_payment,
    unapply_payment,
)
from bayline.services.payments_receipts import (
    remittance_for,
    remittances_for_carrier,
    unapplied_receipts,
)
from bayline.services.portfolio import portfolio
from bayline.services.reports import (
    cash_report,
)
from bayline.services.reports_carriers import (
    aging_report,
)
from bayline.services.statements import carrier_statement
from bayline.store import repositories
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def issued(database: Database) -> dict[str, object]:
    site = build_site(database, MOMENT)
    return {"site": site, "invoice": billed_invoice(database, site, MOMENT)}


def test_a_part_payment_leaves_the_invoice_open(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    receipt = record_payment(
        database, invoice.id, amount="10.00", reference="TRX-1", actor="amira", moment=MOMENT
    )

    assert receipt.amount_cents == 1000
    assert repositories.invoices.get(database, invoice.id).status == "issued"
    assert outstanding_cents(database, invoice.id) == invoice.total_cents - 1000


def test_the_last_instalment_closes_the_invoice(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    record_payment(database, invoice.id, amount="10.00", actor="amira", moment=MOMENT)

    record_payment(
        database, invoice.id, amount="40.00", actor="amira", moment=MOMENT + timedelta(days=1)
    )

    stored = repositories.invoices.get(database, invoice.id)
    assert stored.status == "paid"
    assert stored.paid_at == MOMENT + timedelta(days=1)
    assert outstanding_cents(database, invoice.id) == 0


def test_a_credit_note_lowers_what_the_instalment_has_to_cover(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    issue_credit_note(
        database, invoice.id, amount="20.00", reason="goodwill", actor="amira", moment=MOMENT
    )

    record_payment(database, invoice.id, amount="30.00", actor="amira", moment=MOMENT)

    assert repositories.invoices.get(database, invoice.id).status == "paid"


def test_a_payment_cannot_exceed_what_is_outstanding(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    with pytest.raises(ConflictError):
        record_payment(database, invoice.id, amount="999.00", actor="amira", moment=MOMENT)


def test_a_draft_invoice_cannot_be_paid(database: Database) -> None:
    site = build_site(database, MOMENT)
    book_live_visit(database, site, MOMENT, hours=26)
    draft = draft_for_site(database, site, MOMENT - timedelta(days=1))

    with pytest.raises(ConflictError):
        record_payment(database, draft, amount="1.00", actor="amira", moment=MOMENT)


@pytest.mark.parametrize("amount", ["0", "0.00", "-1.00"])
def test_a_payment_must_be_worth_something(database: Database, issued: dict, amount: str) -> None:
    invoice = issued["invoice"]

    with pytest.raises(ValidationError):
        record_payment(database, invoice.id, amount=amount, actor="amira", moment=MOMENT)


def test_the_receipts_can_be_read_back(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    record_payment(
        database, invoice.id, amount="10.00", reference="TRX-1", actor="amira", moment=MOMENT
    )
    record_payment(
        database,
        invoice.id,
        amount="5.00",
        actor="amira",
        moment=MOMENT + timedelta(days=2),
    )

    receipts = payments_for_invoice(database, invoice.id)

    assert [receipt.amount_cents for receipt in receipts] == [1000, 500]
    assert receipts[0].reference == "TRX-1"


def test_a_payment_is_written_to_the_audit_trail(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    record_payment(database, invoice.id, amount="10.00", actor="amira", moment=MOMENT)

    trail = repositories.audit.list_for_entity(database, "invoice", invoice.id)

    assert "invoice.payment" in [entry.action for entry in trail]


def test_the_receipts_of_a_missing_invoice_are_refused(database: Database) -> None:
    with pytest.raises(NotFoundError):
        payments_for_invoice(database, "inv_missing")


def test_a_draft_reports_the_ceiling_in_its_message(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    with pytest.raises(ConflictError) as caught:
        draft_payment(
            amount=str(invoice.total_cents + 1),
            reference=None,
            invoice=invoice,
            credited_cents=0,
            paid_cents=0,
        )

    assert invoice.number in caught.value.message


def test_outstanding_never_goes_negative() -> None:
    class Fake:
        total_cents = 100
        status = "issued"

    assert domain_outstanding(Fake(), credited_cents=100, paid_cents=100) == 0  # type: ignore[arg-type]


def test_a_voided_invoice_owes_nothing_whatever_was_received() -> None:
    class Fake:
        total_cents = 100
        status = "void"

    assert domain_outstanding(Fake(), credited_cents=0, paid_cents=0) == 0  # type: ignore[arg-type]


def _three_invoices(database: Database, site) -> list:
    """Three issued invoices for one carrier, one visit each."""

    invoices = []
    for day in (0, 30, 60):
        moment = MOMENT + timedelta(days=day)
        book_live_visit(database, site, moment, hours=26)
        drafted = draft_for_site(database, site, moment)
        invoices.append(issue_invoice(database, drafted, actor="amira", moment=moment))
    return invoices


def test_one_cheque_settles_three_invoices(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, second, third = _three_invoices(database, site)
    issue_credit_note(
        database, second.id, amount="10.00", reason="goodwill", actor="amira", moment=MOMENT
    )

    receipt = receive_payment(
        database, first.id, amount="120.00", reference="CHQ-1", actor="amira", moment=MOMENT
    )
    allocate_payment(database, receipt.id, first.id, amount="50.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, second.id, amount="40.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, third.id, amount="30.00", actor="amira", moment=MOMENT)

    assert outstanding_cents(database, first.id) == 0
    assert outstanding_cents(database, second.id) == 0
    assert outstanding_cents(database, third.id) == 2000
    assert repositories.payment_allocations.allocated_total_cents(database, receipt.id) == 12000
    assert [invoice_id for invoice_id, _ in allocations_for_payment(database, receipt.id)] == [
        first.id,
        second.id,
        third.id,
    ]

    # Every surface that shows money says the same thing: 20.00 left on the third
    # invoice, and nothing anywhere else. The date is after the third invoice was
    # raised, because a report about a past month no longer counts invoices that
    # did not exist yet.
    later = MOMENT + timedelta(days=90)
    assert sum(row.outstanding_cents for row in portfolio(database, as_of=later)) == 2000
    buckets = aging_report(database, site["facility"], as_of=later)
    assert sum(bucket.total_cents for bucket in buckets) == 2000
    statement = carrier_statement(
        database, site["carrier"], start=MOMENT, end=MOMENT + timedelta(days=120)
    )
    assert statement.closing_balance_cents == 2000
    assert site_metrics(database).outstanding_cents == 2000


def test_an_allocation_cannot_exceed_what_the_invoice_owes(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, _, _ = _three_invoices(database, site)
    receipt = receive_payment(database, first.id, amount="120.00", actor="amira", moment=MOMENT)

    with pytest.raises(ConflictError) as refused:
        allocate_payment(
            database, receipt.id, first.id, amount="60.00", actor="amira", moment=MOMENT
        )

    assert "cannot be applied to it" in refused.value.message


def test_an_allocation_cannot_exceed_what_the_receipt_holds(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, second, _ = _three_invoices(database, site)
    receipt = receive_payment(database, first.id, amount="50.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, first.id, amount="50.00", actor="amira", moment=MOMENT)

    with pytest.raises(ConflictError) as refused:
        allocate_payment(
            database, receipt.id, second.id, amount="10.00", actor="amira", moment=MOMENT
        )

    assert "left to allocate" in refused.value.message


def test_a_voided_invoice_cannot_be_allocated_to(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, second, _ = _three_invoices(database, site)
    receipt = receive_payment(database, first.id, amount="50.00", actor="amira", moment=MOMENT)
    void_invoice(database, second.id, actor="amira", moment=MOMENT)

    with pytest.raises(ConflictError) as refused:
        allocate_payment(
            database, receipt.id, second.id, amount="10.00", actor="amira", moment=MOMENT
        )

    assert "only an issued invoice can be paid" in refused.value.message


def test_an_invoice_lists_the_receipts_applied_to_it(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, second, _ = _three_invoices(database, site)
    receipt = receive_payment(database, first.id, amount="100.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, second.id, amount="50.00", actor="amira", moment=MOMENT)

    assert [payment.id for payment in payments_for_invoice(database, second.id)] == [receipt.id]
    assert [payment.id for payment in payments_for_invoice(database, first.id)] == []


@pytest.mark.parametrize(
    ("credit", "receipt", "allocated"),
    [
        ("0.00", "0.00", "0.00"),
        ("10.00", "0.00", "0.00"),
        ("0.00", "20.00", "20.00"),
        ("0.00", "20.00", "12.50"),
        ("10.00", "20.00", "15.00"),
        ("50.00", "0.00", "0.00"),
    ],
    ids=["untouched", "credited", "paid", "partly-paid", "both", "settled-by-credit"],
)
def test_the_money_invariant_holds_on_every_surface(
    database: Database, credit: str, receipt: str, allocated: str
) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    if credit != "0.00":
        issue_credit_note(
            database, invoice.id, amount=credit, reason="goodwill", actor="amira", moment=MOMENT
        )
    if receipt != "0.00":
        paid = receive_payment(database, invoice.id, amount=receipt, actor="amira", moment=MOMENT)
        if allocated != "0.00":
            allocate_payment(
                database, paid.id, invoice.id, amount=allocated, actor="amira", moment=MOMENT
            )

    credited = repositories.credit_notes.credited_total_cents(database, invoice.id)
    paid = repositories.payments.paid_total_cents(database, invoice.id)
    owed = outstanding_cents(database, invoice.id)

    assert owed == max(0, invoice.total_cents - credited - paid)
    assert sum(row.outstanding_cents for row in portfolio(database, as_of=MOMENT)) == owed
    buckets = aging_report(database, site["facility"], as_of=MOMENT)
    assert sum(bucket.total_cents for bucket in buckets) == owed
    assert site_metrics(database).outstanding_cents == owed

    # The statement counts money applied to invoices; a receipt holding money is
    # money on account, reported by `payment unapplied` rather than as a balance.
    statement = carrier_statement(
        database, site["carrier"], start=MOMENT, end=MOMENT + timedelta(days=120)
    )
    # The statement counts what was applied to invoices; money on account is
    # reported by `payment unapplied`, not as a lower balance.
    assert statement.closing_balance_cents == owed

    # Whatever the combination, the books agree with themselves.
    assert check_money(database) == []


def test_cash_holding_no_invoice_is_listed_with_what_is_left(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, second, _ = _three_invoices(database, site)
    cheque = receive_payment(
        database, first.id, amount="120.00", reference="CHQ-9", actor="amira", moment=MOMENT
    )
    allocate_payment(database, cheque.id, first.id, amount="50.00", actor="amira", moment=MOMENT)

    assert unapplied_receipts(database) == [(cheque, 7000)]

    exact = receive_payment(database, second.id, amount="50.00", actor="amira", moment=MOMENT)
    allocate_payment(database, exact.id, second.id, amount="50.00", actor="amira", moment=MOMENT)

    # A receipt applied in full is not cash the site is holding, so it leaves the list.
    assert unapplied_receipts(database) == [(cheque, 7000)]


def test_the_unapplied_list_can_be_asked_about_one_carrier(database: Database) -> None:
    """A bookkeeper chasing one account asks about that account, not the site."""

    site = build_site(database, MOMENT)
    first, _, _ = _three_invoices(database, site)
    cheque = receive_payment(
        database, first.id, amount="120.00", reference="CHQ-9", actor="amira", moment=MOMENT
    )
    other = create_carrier(database, code="OTHER", name="Other", actor="amira", moment=MOMENT)

    assert unapplied_receipts(database, carrier_id=site["carrier"]) == [(cheque, 12000)]
    assert unapplied_receipts(database, carrier_id=other.id) == []


def test_applying_more_of_the_same_cheque_adds_to_the_same_allocation(database: Database) -> None:
    site = build_site(database, MOMENT)
    first, _, _ = _three_invoices(database, site)
    cheque = receive_payment(database, first.id, amount="120.00", actor="amira", moment=MOMENT)

    allocate_payment(database, cheque.id, first.id, amount="20.00", actor="amira", moment=MOMENT)
    allocate_payment(database, cheque.id, first.id, amount="30.00", actor="amira", moment=MOMENT)

    # One row for the pair, holding what the two commands decided together.
    assert allocations_for_payment(database, cheque.id) == [(first.id, 5000)]
    assert outstanding_cents(database, first.id) == 0
    assert repositories.invoices.get(database, first.id).status == "paid"


def test_the_invoice_csv_carries_what_is_still_owed(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    issue_credit_note(
        database, invoice.id, amount="5.00", reason="goodwill", actor="amira", moment=MOMENT
    )
    receipt = receive_payment(database, invoice.id, amount="20.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, invoice.id, amount="20.00", actor="amira", moment=MOMENT)

    rows = export_invoices(database, site["facility"]).splitlines()

    assert rows[1].endswith(f",500,2000,0,{invoice.total_cents - 2500}")


def test_the_cash_report_splits_what_was_applied_from_what_is_held(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    cheque = receive_payment(
        database, invoice.id, amount="120.00", reference="CHQ-5", actor="amira", moment=MOMENT
    )
    allocate_payment(database, cheque.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)
    later = MOMENT + timedelta(days=30)

    rows = cash_report(
        database, site["facility"], start=MOMENT - timedelta(days=1), end=MOMENT + timedelta(days=1)
    )

    assert [(row.payment_id, row.amount_cents, row.applied_cents) for row in rows] == [
        (cheque.id, 12000, 5000)
    ]
    assert rows[0].unapplied_cents == 7000
    assert rows[0].reference == "CHQ-5"

    # Cash that arrived outside the window is not in it.
    assert cash_report(database, site["facility"], start=later, end=later + timedelta(days=1)) == []

    # Nor is another carrier's cash, when the report is asked about one account.
    other = create_carrier(database, code="OTHER", name="Other", actor="amira", moment=MOMENT)
    window = {"start": MOMENT - timedelta(days=1), "end": MOMENT + timedelta(days=1)}
    assert [
        row.payment_id
        for row in cash_report(database, site["facility"], carrier_id=site["carrier"], **window)
    ] == [cheque.id]
    assert cash_report(database, site["facility"], carrier_id=other.id, **window) == []


def test_a_report_about_a_past_month_does_not_know_about_later_money(
    database: Database,
) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    later = MOMENT + timedelta(days=30)
    receipt = receive_payment(database, invoice.id, amount="20.00", actor="amira", moment=later)
    allocate_payment(database, receipt.id, invoice.id, amount="20.00", actor="amira", moment=later)
    issue_credit_note(
        database, invoice.id, amount="5.00", reason="goodwill", actor="amira", moment=later
    )

    before = MOMENT + timedelta(days=1)
    assert outstanding_cents(database, invoice.id, as_of=before) == invoice.total_cents
    buckets = aging_report(database, site["facility"], as_of=before)
    assert sum(bucket.total_cents for bucket in buckets) == invoice.total_cents
    assert (
        sum(row.outstanding_cents for row in portfolio(database, as_of=before))
        == invoice.total_cents
    )

    # The same question asked today sees both the cheque and the credit note.
    today = later + timedelta(days=1)
    assert outstanding_cents(database, invoice.id, as_of=today) == invoice.total_cents - 2500


def test_an_invoice_raised_after_the_report_date_is_not_in_it(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)

    before = MOMENT - timedelta(days=1)

    buckets = aging_report(database, site["facility"], as_of=before)
    assert sum(bucket.total_cents for bucket in buckets) == 0
    assert invoice.issued_at is not None and invoice.issued_at > before


def test_an_allocation_is_capped_by_what_the_receipt_still_holds(
    database: Database, issued: dict
) -> None:
    """The remainder is asked of the one rule, not subtracted a second time here."""

    invoice = issued["invoice"]
    receipt = Payment(
        id="pay_1",
        facility_id=invoice.facility_id,
        invoice_id=invoice.id,
        carrier_id=invoice.carrier_id,
        amount_cents=1000,
        reference=None,
        received_at=MOMENT,
        created_at=MOMENT,
    )

    allowed = draft_allocation(
        amount=600,
        invoice=invoice,
        payment=receipt,
        credited_cents=0,
        paid_cents=0,
        allocated_cents=400,
    )

    assert allowed == 600
    assert unallocated_cents(receipt, allocated_cents=400) == 600
    # Money that came in on this receipt and went back out is no longer held.
    assert unallocated_cents(receipt, allocated_cents=400, refunded_cents=200) == 400
    with pytest.raises(ConflictError) as refunded_refused:
        draft_allocation(
            amount=401,
            invoice=invoice,
            payment=receipt,
            credited_cents=0,
            paid_cents=0,
            allocated_cents=400,
            refunded_cents=200,
        )
    assert "left to allocate" in str(refunded_refused.value)
    with pytest.raises(ConflictError) as refused:
        draft_allocation(
            amount=601,
            invoice=invoice,
            payment=receipt,
            credited_cents=0,
            paid_cents=0,
            allocated_cents=400,
        )
    assert "600 cents left to allocate" in str(refused.value)


def test_a_money_amount_has_to_be_a_money_value_and_more_than_nothing() -> None:
    """One rule for the two things every money command says about its amount."""

    assert positive_cents(250) == 250
    assert positive_cents("2.50") == 250
    for refused in (0, "0.00", -1, "-0.01"):
        with pytest.raises(ValidationError):
            positive_cents(refused)
    for not_money in (None, 2.5, True):
        with pytest.raises(ValidationError):
            positive_cents(not_money)


def test_one_receipt_can_settle_two_invoices_of_the_same_carrier(database: Database) -> None:
    """A cheque is written for a round figure, not for one invoice.

    The receipt arrives against one invoice, holds money no invoice has been
    charged with, and is then applied to two of the carrier's invoices. What is
    left over, what each invoice owes and what the books say all have to agree.
    """

    site = build_site(database, MOMENT)
    first = billed_invoice(database, site, MOMENT)
    later = MOMENT + timedelta(days=40)
    book_live_visit(database, site, later)
    second = issue_invoice(
        database, draft_for_site(database, site, later), actor="amira", moment=later
    )

    receipt = receive_payment(database, first.id, amount="30.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, first.id, amount="20.00", actor="amira", moment=MOMENT)
    allocate_payment(database, receipt.id, second.id, amount="10.00", actor="amira", moment=MOMENT)

    allocated = repositories.payment_allocations.allocated_total_cents(database, receipt.id)
    assert unallocated_cents(receipt, allocated_cents=allocated) == 0
    assert outstanding_cents(database, first.id) == first.total_cents - 2000
    assert outstanding_cents(database, second.id) == second.total_cents - 1000
    assert check_money(database) == []


def test_money_applied_by_mistake_can_be_taken_off(database: Database, issued: dict) -> None:
    """The invoice owes it again, the receipt keeps it, and the books stay quiet."""

    invoice = issued["invoice"]
    receipt = record_payment(
        database, invoice.id, amount="20.00", reference="TRX-1", actor="amira", moment=MOMENT
    )

    unapply_payment(
        database,
        receipt.id,
        invoice.id,
        amount="5.00",
        reason="applied to the wrong invoice",
        actor="amira",
        moment=MOMENT,
    )

    assert outstanding_cents(database, invoice.id) == invoice.total_cents - 1500
    assert (
        repositories.payment_allocations.allocated_between_cents(database, receipt.id, invoice.id)
        == 1500
    )
    assert unallocated_cents(receipt, allocated_cents=1500) == 500
    assert check_money(database) == []
    entry = repositories.audit.list_recent(database, limit=1)[0]
    assert entry.action == "payment.unapply"
    assert entry.detail["amount_cents"] == 500


def test_taking_off_more_than_was_applied_is_refused(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    receipt = record_payment(
        database, invoice.id, amount="20.00", reference="TRX-1", actor="amira", moment=MOMENT
    )

    with pytest.raises(ConflictError) as refused:
        unapply_payment(
            database,
            receipt.id,
            invoice.id,
            amount="25.00",
            reason="too much",
            actor="amira",
            moment=MOMENT,
        )

    assert "2000 cents applied" in str(refused.value)
    assert outstanding_cents(database, invoice.id) == invoice.total_cents - 2000


def test_taking_off_the_last_payment_reopens_a_paid_invoice(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    receipt = record_payment(
        database, invoice.id, amount="50.00", reference="TRX-1", actor="amira", moment=MOMENT
    )
    assert repositories.invoices.get(database, invoice.id).status == "paid"

    unapply_payment(
        database,
        receipt.id,
        invoice.id,
        amount="50.00",
        reason="wrong invoice",
        actor="amira",
        moment=MOMENT + timedelta(days=1),
    )

    stored = repositories.invoices.get(database, invoice.id)
    assert stored.status == "issued"
    assert stored.paid_at is None
    assert outstanding_cents(database, invoice.id) == invoice.total_cents
    assert repositories.payment_allocations.count_for_invoice(database, invoice.id) == 0


def test_one_cheque_is_spread_over_the_oldest_open_invoices(database: Database) -> None:
    """A cheque covering several bills closes them oldest first and leaves what it cannot pay."""

    site = build_site(database, MOMENT)
    first = billed_invoice(database, site, MOMENT)
    second = billed_invoice(database, site, MOMENT + timedelta(days=40))
    receipt = receive_payment(
        database,
        second.id,
        amount=first.total_cents + second.total_cents - 1000,
        actor="amira",
        moment=MOMENT + timedelta(days=41),
    )

    applied = spread_payment(
        database, receipt.id, actor="amira", moment=MOMENT + timedelta(days=41)
    )

    assert [invoice_id for invoice_id, _amount in applied] == [first.id, second.id]
    assert applied[0][1] == first.total_cents
    assert applied[1][1] == second.total_cents - 1000
    assert outstanding_for(database, repositories.invoices.get(database, first.id)) == 0
    assert outstanding_for(database, repositories.invoices.get(database, second.id)) == 1000
    assert (
        unallocated_cents(
            repositories.payments.get(database, receipt.id),
            allocated_cents=first.total_cents + second.total_cents - 1000,
        )
        == 0
    )


def test_spreading_a_receipt_with_nothing_left_is_refused(database: Database) -> None:
    """A receipt that has been spent cannot be spent again."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = record_payment(
        database, invoice.id, amount=invoice.total_cents, actor="amira", moment=MOMENT
    )

    with pytest.raises(ConflictError) as refused:
        spread_payment(database, receipt.id, actor="amira", moment=MOMENT)

    assert "no money left to apply" in refused.value.message


def test_the_arrival_rule_keeps_the_day_and_refuses_the_future() -> None:
    """One rule decides the date a receipt carries."""

    moment = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)

    assert arrival(moment, None) == moment
    assert arrival(moment, datetime(2026, 2, 27, 9, 0, tzinfo=timezone.utc)) == datetime(
        2026, 2, 27, 9, 0, tzinfo=timezone.utc
    )
    with pytest.raises(ConflictError) as refused:
        arrival(moment, datetime(2026, 3, 3, 9, 0, tzinfo=timezone.utc))
    assert "has not happened yet" in refused.value.message


def test_a_carrier_remittance_lists_its_own_receipts_in_the_window(
    database: Database, issued: dict
) -> None:
    site = issued["site"]
    invoice = issued["invoice"]
    other = create_carrier(database, name="Delta Freight", code="DLT", actor="amira")
    early = record_payment(
        database, invoice.id, amount="5.00", reference="MARCH-1", actor="amira", moment=MOMENT
    )
    late = record_payment(
        database,
        invoice.id,
        amount="5.00",
        reference="APRIL-1",
        actor="amira",
        moment=MOMENT + timedelta(days=40),
    )
    receive_on_account(
        database,
        facility_id=site["facility"],
        carrier_id=other.id,
        amount="5.00",
        reference="DELTA-1",
        actor="amira",
        moment=MOMENT,
    )

    advices = remittances_for_carrier(
        database,
        site["facility"],
        site["carrier"],
        after=MOMENT - timedelta(days=1),
        before=MOMENT + timedelta(days=1),
    )

    assert [advice.reference for advice in advices] == ["MARCH-1"]
    assert advices[0].payment_id == early.id
    assert late.id not in {advice.payment_id for advice in advices}


def test_the_remittance_window_counts_the_day_the_money_arrived(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    receipt = record_payment(
        database, invoice.id, amount="5.00", reference="EDGE", actor="amira", moment=MOMENT
    )

    assert received_within(receipt, after=MOMENT, before=MOMENT)
    assert not received_within(receipt, after=MOMENT + timedelta(seconds=1))
    assert not received_within(receipt, before=MOMENT - timedelta(seconds=1))


def test_the_carrier_list_says_what_the_single_advice_says(
    database: Database, issued: dict
) -> None:
    site = issued["site"]
    invoice = issued["invoice"]
    receipt = record_payment(
        database, invoice.id, amount="5.00", reference="ONE", actor="amira", moment=MOMENT
    )

    listed = remittances_for_carrier(database, site["facility"], site["carrier"])

    assert listed == [remittance_for(database, receipt.id)]
