"""Credit notes: the ceiling, the numbering and what the reports net out."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import book_live_visit, build_site, sample_invoice

from bayline.domain.credits import draft_credit, tax_left_cents, tax_share_cents
from bayline.domain.invoicing import outstanding_cents as domain_outstanding
from bayline.domain.reports_money_aging import (
    invoice_aging,
)
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.billing import outstanding_cents
from bayline.services.carriers import create_carrier
from bayline.services.credits import (
    credits_for_invoice,
    issue_credit_note,
    plan_credit_reversal,
    reverse_credit_note,
)
from bayline.services.credits_reports import (
    credits_by_carrier,
    credits_by_month,
    list_credits,
)
from bayline.services.integrity import check_money
from bayline.services.invoicing import draft_invoice, issue_invoice
from bayline.services.payments import record_payment
from bayline.services.reports_carriers import (
    aging_report,
)
from bayline.store import repositories
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _draft(database: Database, site: dict[str, str]):
    """Draft the February invoice the credit tests work on."""

    return draft_invoice(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        period_start=MOMENT - timedelta(days=1),
        period_end=MOMENT + timedelta(days=3),
        actor="amira",
        moment=MOMENT,
    )


def _issue(database: Database, site: dict[str, str]):
    """Draft and issue the invoice the credit tests work on."""

    return issue_invoice(database, _draft(database, site).id, actor="amira", moment=MOMENT)


def _credit(
    database: Database,
    invoice: object,
    *,
    amount: str = "5.00",
    reason: str = "goodwill",
    moment: datetime = MOMENT,
):
    """Raise one credit note with the defaults these tests share."""

    return issue_credit_note(
        database, invoice.id, amount=amount, reason=reason, actor="amira", moment=moment
    )


@pytest.fixture()
def issued(database: Database) -> dict[str, object]:
    site = build_site(database, MOMENT)
    book_live_visit(database, site, MOMENT, hours=26)
    issued_invoice = _issue(database, site)
    return {"site": site, "invoice": issued_invoice}


def test_a_credit_reduces_what_is_outstanding(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    note = _credit(database, invoice, amount="25.00", reason="late door assignment")

    assert note.amount_cents == 2500
    assert note.number.startswith("CN-")
    assert outstanding_cents(database, invoice.id) == invoice.total_cents - 2500


def test_credit_notes_are_numbered_in_their_own_series(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    first = _credit(database, invoice, amount="10.00", reason="one")
    second = _credit(database, invoice, amount="10.00", reason="two")

    assert first.number.endswith("00001")
    assert second.number.endswith("00002")


def test_a_credit_cannot_exceed_what_is_left(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    _credit(database, invoice, amount=f"{invoice.total_cents / 100:.2f}", reason="all of it")

    with pytest.raises(ConflictError):
        _credit(database, invoice, amount="1.00", reason="one more")


def test_a_draft_invoice_cannot_be_credited(database: Database) -> None:
    site = build_site(database, MOMENT)
    book_live_visit(database, site, MOMENT, hours=26)
    invoice = _draft(database, site)

    with pytest.raises(ConflictError):
        _credit(database, invoice, amount="1.00", reason="wrong")


@pytest.mark.parametrize("amount", ["0", "0.00", "-5.00"])
def test_a_credit_must_be_worth_something(database: Database, issued: dict, amount: str) -> None:
    invoice = issued["invoice"]

    with pytest.raises(ValidationError):
        _credit(database, invoice, amount=amount, reason="nothing")


def test_a_credit_needs_a_reason(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    with pytest.raises(ValidationError):
        _credit(database, invoice, amount="5.00", reason="   ")


def test_the_notes_against_an_invoice_can_be_read_back(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    _credit(database, invoice, amount="5.00", reason="short load")

    notes = credits_for_invoice(database, invoice.id)

    assert [note.reason for note in notes] == ["short load"]


def test_the_facility_listing_needs_a_real_facility(database: Database) -> None:
    with pytest.raises(NotFoundError):
        list_credits(database, "fac_missing")


def test_aging_reports_the_money_after_the_credit(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    _credit(database, invoice, amount="50.00", reason="settled dispute")

    buckets = aging_report(database, site["facility"], as_of=MOMENT)

    assert sum(bucket.total_cents for bucket in buckets) == invoice.total_cents - 5000


def test_aging_without_credits_is_unchanged() -> None:
    site_invoice = _invoice(total_cents=10_000)

    buckets = invoice_aging(invoices=[site_invoice], as_of=MOMENT)

    assert sum(bucket.total_cents for bucket in buckets) == 10_000


def test_outstanding_never_goes_negative() -> None:
    assert domain_outstanding(_invoice(total_cents=100), credited_cents=500) == 0


def test_the_draft_credit_reports_the_ceiling(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    with pytest.raises(ConflictError) as caught:
        draft_credit(
            amount=str(invoice.total_cents + 1),
            reason="too much",
            invoice=invoice,
            already_credited_cents=0,
        )

    assert invoice.number in caught.value.message


def test_a_credit_is_written_to_the_audit_trail(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    _credit(database, invoice, amount="1.00", reason="goodwill")

    trail = repositories.audit.list_for_entity(database, "invoice", invoice.id)

    assert "credit.issue" in [entry.action for entry in trail]


def _invoice(*, total_cents: int, subtotal_cents: int | None = None, tax_cents: int = 0):
    from bayline.domain.invoicing import Invoice

    return Invoice(
        id="inv_1",
        facility_id="fac_a",
        carrier_id="car_1",
        number="NORTH-2026-00001",
        period_start=MOMENT,
        period_end=MOMENT + timedelta(days=1),
        status="issued",
        issued_at=MOMENT,
        due_at=MOMENT + timedelta(days=30),
        subtotal_cents=total_cents if subtotal_cents is None else subtotal_cents,
        tax_cents=tax_cents,
        total_cents=total_cents,
        created_at=MOMENT,
        updated_at=MOMENT,
        lines=(),
    )


def test_a_credit_carries_the_invoice_tax_rate() -> None:
    taxed = _invoice(total_cents=11_400, subtotal_cents=10_000, tax_cents=1_400)

    assert tax_share_cents(taxed, 11_400) == 1_400
    assert tax_share_cents(taxed, 5_700) == 700


def test_a_tax_free_invoice_credits_without_tax() -> None:
    plain = _invoice(total_cents=5_000)

    assert tax_share_cents(plain, 2_500) == 0


def test_a_credit_that_covers_the_whole_invoice_closes_it(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    _credit(database, invoice, amount=f"{invoice.total_cents // 100}.00", reason="billed twice")

    assert outstanding_cents(database, invoice.id) == 0
    assert repositories.invoices.get(database, invoice.id).status == "paid"
    assert repositories.invoices.get(database, invoice.id).paid_at is not None


def test_a_credit_that_leaves_something_owed_keeps_the_invoice_open(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]

    _credit(database, invoice, amount="1.00")

    assert repositories.invoices.get(database, invoice.id).status == "issued"


def test_the_two_tax_apportionments_meet_at_the_ends(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]

    # A credit for the whole invoice takes the whole tax back; leaving every charge
    # in place keeps the whole tax; taking every charge away leaves none.
    assert tax_share_cents(invoice, invoice.total_cents) == invoice.tax_cents
    assert tax_left_cents(invoice, invoice.subtotal_cents) == invoice.tax_cents
    assert tax_left_cents(invoice, 0) == 0


def test_half_the_invoice_carries_half_the_tax(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    half_net = invoice.subtotal_cents // 2

    left = tax_left_cents(invoice, half_net)
    taken = invoice.tax_cents - left

    # Whichever end it is read from, the two halves add back to the invoice's tax.
    assert left + taken == invoice.tax_cents
    assert abs(left - taken) <= 1


def test_aging_can_be_asked_about_one_carrier(database: Database, issued: dict) -> None:
    """A chase call is about one account, so the aging report can be narrowed to it."""

    invoice = issued["invoice"]
    site = issued["site"]
    _credit(database, invoice, amount="10.00", reason="settled dispute")
    other = create_carrier(database, code="OTHER", name="Other", actor="amira", moment=MOMENT)

    mine = aging_report(database, site["facility"], as_of=MOMENT, carrier_id=site["carrier"])
    theirs = aging_report(database, site["facility"], as_of=MOMENT, carrier_id=other.id)

    assert sum(bucket.total_cents for bucket in mine) == invoice.total_cents - 1000
    assert sum(bucket.total_cents for bucket in theirs) == 0


def test_the_credit_list_can_be_asked_about_one_carrier(database: Database, issued: dict) -> None:
    """A carrier asking what it was credited gets its own notes, not the site's."""

    invoice = issued["invoice"]
    site = issued["site"]
    _credit(database, invoice, amount="5.00", reason="goodwill")
    other = create_carrier(database, code="OTHER", name="Other", actor="amira", moment=MOMENT)

    assert len(list_credits(database, site["facility"])) == 1
    assert len(list_credits(database, site["facility"], carrier_id=site["carrier"])) == 1
    assert list_credits(database, site["facility"], carrier_id=other.id) == []


def test_a_paid_invoice_has_nothing_left_to_credit(database: Database, issued: dict) -> None:
    """Credits count receipts, not just earlier credits.

    Before this, a fully paid invoice still read as fully creditable, so a credit
    note could take the books past the invoice total and the money check said so.
    """

    invoice = issued["invoice"]
    record_payment(database, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    with pytest.raises(ConflictError) as refused:
        _credit(database, invoice, amount="5.00", reason="goodwill after payment")

    assert "0 cents left to credit" in str(refused.value)
    assert check_money(database) == []


def test_the_credit_audit_line_says_what_had_already_arrived(
    database: Database, issued: dict
) -> None:
    """A reader of the audit trail needs both numbers the ceiling was measured on."""

    invoice = issued["invoice"]
    record_payment(database, invoice.id, amount="20.00", actor="amira", moment=MOMENT)

    note = _credit(database, invoice, amount="5.00")

    entries = repositories.audit.list_recent(database, limit=5)
    entry = next(row for row in entries if row.detail.get("number") == note.number)
    assert entry.detail["credited_before_cents"] == 0
    assert entry.detail["paid_before_cents"] == 2000


def test_a_reversed_credit_note_stops_counting_from_that_moment(
    database: Database, issued: dict
) -> None:
    """The row and its number stay; every total stops counting it from the reversal."""

    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00")
    assert repositories.credit_notes.credited_total_cents(database, invoice.id) == 500

    with database.transaction():
        repositories.credit_notes.reverse(database, note.id, moment=MOMENT + timedelta(days=1))

    assert repositories.credit_notes.credited_total_cents(database, invoice.id) == 0
    assert outstanding_cents(database, invoice.id) == invoice.total_cents
    assert (
        repositories.credit_notes.credited_total_cents(
            database, invoice.id, until=MOMENT + timedelta(hours=12)
        )
        == 500
    )


def test_reversing_a_credit_that_closed_the_invoice_reopens_it(
    database: Database, issued: dict
) -> None:
    """The money is owed again, so every report that counts issued invoices sees it."""

    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="50.00", reason="billed twice")
    assert repositories.invoices.get(database, invoice.id).status == "paid"

    reversed_note = reverse_credit_note(
        database,
        note.id,
        reason="raised by mistake",
        actor="amira",
        moment=MOMENT + timedelta(days=1),
    )

    assert reversed_note.reversed_at is not None
    stored = repositories.invoices.get(database, invoice.id)
    assert stored.status == "issued"
    assert stored.issued_at == invoice.issued_at
    assert outstanding_cents(database, invoice.id) == invoice.total_cents
    entry = repositories.audit.list_recent(database, limit=1)[0]
    assert entry.action == "credit.reverse"
    assert entry.detail["reopened"] is True


def test_a_credit_note_cannot_be_reversed_twice(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00")
    reverse_credit_note(
        database, note.id, reason="mistake", actor="amira", moment=MOMENT + timedelta(days=1)
    )

    with pytest.raises(ConflictError) as refused:
        reverse_credit_note(
            database, note.id, reason="again", actor="amira", moment=MOMENT + timedelta(days=2)
        )

    assert "already reversed" in str(refused.value)


def test_a_reversal_preview_says_what_the_invoice_will_owe(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00", reason="goodwill")
    record_payment(database, invoice.id, amount="45.00", actor="amira", moment=MOMENT)

    plan = plan_credit_reversal(database, note.id, reason="raised in error")

    assert plan.reopens is True
    assert plan.owed_after_cents == 500
    assert plan.invoice.number == invoice.number
    assert plan.reason == "raised in error"


def test_the_preview_promises_exactly_what_the_reversal_does(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00", reason="goodwill")
    record_payment(database, invoice.id, amount="45.00", actor="amira", moment=MOMENT)
    plan = plan_credit_reversal(database, note.id, reason="raised in error")

    reverse_credit_note(
        database,
        note.id,
        reason="raised in error",
        actor="amira",
        moment=MOMENT + timedelta(days=1),
    )

    stored = repositories.invoices.get(database, invoice.id)
    assert stored.status == "issued"
    assert outstanding_cents(database, invoice.id) == plan.owed_after_cents


def test_a_preview_on_an_open_invoice_promises_no_reopening(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00", reason="goodwill")

    plan = plan_credit_reversal(database, note.id, reason="raised in error")

    assert plan.reopens is False
    assert plan.owed_after_cents == invoice.total_cents


def test_a_reversal_preview_changes_nothing(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00", reason="goodwill")
    before = outstanding_cents(database, invoice.id)
    audit_before = len(repositories.audit.list_recent(database, limit=50))

    plan_credit_reversal(database, note.id, reason="raised in error")

    assert repositories.credit_notes.get(database, note.id).reversed_at is None
    assert outstanding_cents(database, invoice.id) == before
    assert len(repositories.audit.list_recent(database, limit=50)) == audit_before


def test_a_reversal_preview_refuses_what_the_write_refuses(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    note = _credit(database, invoice, amount="5.00", reason="goodwill")
    with pytest.raises(ValidationError):
        plan_credit_reversal(database, note.id, reason="   ")
    reverse_credit_note(
        database, note.id, reason="mistake", actor="amira", moment=MOMENT + timedelta(days=1)
    )

    with pytest.raises(ConflictError) as refused:
        plan_credit_reversal(database, note.id, reason="again")

    assert "already reversed" in str(refused.value)


def test_credit_notes_are_added_up_by_the_month_they_were_raised(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    first = _credit(database, invoice, amount="5.00", reason="one")
    second = _credit(
        database, invoice, amount="7.00", reason="two", moment=MOMENT + timedelta(days=40)
    )

    months = credits_by_month(database, site["facility"])

    assert [month.month_start.isoformat() for month in months] == ["2026-03-01", "2026-04-01"]
    assert months[0].notes == 1
    assert months[0].credited_cents == first.amount_cents
    assert months[1].credited_cents == second.amount_cents
    assert sum(month.credited_cents for month in months) == first.amount_cents + second.amount_cents


def test_a_note_taken_back_stays_in_the_month_it_was_raised(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    note = _credit(database, invoice, amount="5.00", reason="one")
    reverse_credit_note(
        database, note.id, reason="mistake", actor="amira", moment=MOMENT + timedelta(days=40)
    )

    months = credits_by_month(database, site["facility"])

    assert len(months) == 1
    assert months[0].month_start.isoformat() == "2026-03-01"
    assert months[0].reversed_notes == 1
    assert months[0].reversed_cents == note.amount_cents


def test_the_month_roll_up_holds_what_the_list_holds(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    _credit(database, invoice, amount="5.00", reason="one")
    _credit(database, invoice, amount="7.00", reason="two")

    listed = list_credits(database, site["facility"])
    months = credits_by_month(database, site["facility"])

    assert sum(month.credited_cents for month in months) == sum(
        note.amount_cents for note in listed
    )


def test_credit_notes_are_added_up_per_carrier(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    _credit(database, invoice, amount="5.00", reason="one")
    _credit(database, invoice, amount="7.00", reason="two")

    rolled = credits_by_carrier(database, site["facility"])

    assert [row.name for row in rolled] == ["Acme"]
    assert rolled[0].notes == 2
    assert rolled[0].credited_cents == 1200
    assert rolled[0].carrier_id == site["carrier"]


def test_the_carrier_roll_up_holds_what_the_list_holds(database: Database, issued: dict) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    _credit(database, invoice, amount="5.00", reason="one")

    listed = list_credits(database, site["facility"])
    rolled = credits_by_carrier(database, site["facility"])

    assert sum(row.credited_cents for row in rolled) == sum(note.amount_cents for note in listed)


def test_a_tax_free_invoice_shares_no_tax(database: Database) -> None:
    invoice = sample_invoice(total_cents=0, tax_cents=0)

    assert tax_share_cents(invoice, 500) == 0


def test_a_reversed_note_is_counted_in_the_carrier_roll_up(
    database: Database, issued: dict
) -> None:
    invoice = issued["invoice"]
    site = issued["site"]
    note = _credit(database, invoice, amount="5.00", reason="one")
    reverse_credit_note(
        database, note.id, reason="mistake", actor="amira", moment=MOMENT + timedelta(days=1)
    )

    rolled = credits_by_carrier(database, site["facility"])

    assert rolled[0].reversed_notes == 1
    assert rolled[0].reversed_cents == note.amount_cents
