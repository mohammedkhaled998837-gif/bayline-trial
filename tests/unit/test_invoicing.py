"""Invoice drafting from real visits, with exact money assertions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import (
    MOMENT,
    arrive,
    billed_invoice,
    build_site,
    confirmed_appointment,
    depart,
)
from tests.support import sample_invoice as _invoice

from bayline.domain.invoicing import (
    DEFAULT_PAYMENT_TERM_DAYS,
    InvoiceLineDraft,
    draft_period,
    invoice_number,
    outstanding_cents,
    settled_cents,
    subtotal_after_credit,
    totals,
    transition,
)
from bayline.domain.invoicing_terms import due_within, term_days
from bayline.errors import ConflictError, NotFoundError, TransitionError, ValidationError
from bayline.money import percent_of
from bayline.services.appointments import advance_appointment
from bayline.services.carriers import create_carrier
from bayline.services.facilities import create_facility
from bayline.services.gate import list_visits, record_gate_event
from bayline.services.invoice_planning import plan_invoice, visit_charge
from bayline.services.invoicing import draft_invoice, issue_invoice, list_invoices, void_invoice
from bayline.store import repositories
from bayline.store.db import Database

DAY = 1440


@pytest.fixture()
def scenario(database: Database, moment: datetime) -> dict[str, str]:
    site = build_site(database, moment)
    appointment = confirmed_appointment(database, site, moment)
    return {**site, "appointment": appointment.id}


def _draft(
    database: Database, scenario: dict[str, str], moment: datetime, **changes: object
) -> object:
    """Draft the scenario's invoice for the thirty days after ``moment``."""

    arguments: dict[str, object] = {
        "facility_id": scenario["facility"],
        "carrier_id": scenario["carrier"],
        "period_start": moment,
        "period_end": moment + timedelta(days=30),
        "actor": "amira",
        "moment": moment,
    }
    arguments.update(changes)
    return draft_invoice(database, **arguments)  # type: ignore[arg-type]


def _stay(
    database: Database,
    scenario: dict[str, str],
    moment: datetime,
    *,
    hours: int,
    trailer: str = "TRL-1",
) -> None:
    site = {**scenario, "carrier": scenario["carrier"], "facility": scenario["facility"]}
    arrive(
        database,
        site,
        moment,
        trailer=trailer,
        offset_hours=1,
        appointment_id=scenario["appointment"],
    )
    if repositories.appointments.get(database, scenario["appointment"]).status == "confirmed":
        advance_appointment(
            database, scenario["appointment"], status="checked_in", actor="amira", moment=moment
        )
    depart(
        database,
        site,
        moment,
        trailer=trailer,
        offset_hours=1 + hours,
        appointment_id=scenario["appointment"],
    )


def _issued(database: Database, scenario: dict[str, str], moment: datetime) -> object:
    """Stay, draft and issue an invoice for the scenario."""

    _stay(database, scenario, moment, hours=26)
    invoice = _draft(database, scenario, moment)
    return issue_invoice(database, invoice.id, actor="amira", moment=moment)


def test_invoice_bills_one_detention_line_for_a_late_trailer(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)

    invoice = _draft(database, scenario, moment)

    assert invoice.number == "NORTH-2026-00001"
    assert invoice.subtotal_cents == 5000
    assert invoice.tax_cents == 0
    assert invoice.total_cents == 5000
    assert len(invoice.lines) == 1
    line = invoice.lines[0]
    assert line.kind == "detention"
    assert line.quantity_minutes == DAY
    assert line.unit_rate_cents == 5000
    assert line.amount_cents == 5000
    assert line.appointment_id == scenario["appointment"]


def test_tax_is_applied_in_basis_points(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)

    invoice = draft_invoice(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        period_start=moment,
        period_end=moment + timedelta(days=30),
        tax_basis_points=825,
        actor="amira",
        moment=moment,
    )

    assert invoice.subtotal_cents == 5000
    assert invoice.tax_cents == 413
    assert invoice.total_cents == 5413


def test_a_visit_inside_free_time_produces_no_invoice(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=1)

    with pytest.raises(ConflictError) as raised:
        _draft(database, scenario, moment)

    assert "free time" in raised.value.message


def test_a_period_without_completed_visits_is_refused(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    with pytest.raises(ConflictError):
        _draft(database, scenario, moment)


def test_an_open_visit_is_not_billed(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    record_gate_event(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        trailer_number="TRL-1",
        kind="arrival",
        occurred_at=moment + timedelta(hours=1),
        appointment_id=scenario["appointment"],
        actor="gate",
        moment=moment,
    )

    with pytest.raises(ConflictError):
        _draft(database, scenario, moment)


def test_visit_charge_refuses_an_open_visit(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    record_gate_event(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        trailer_number="TRL-1",
        kind="arrival",
        occurred_at=moment + timedelta(hours=1),
        appointment_id=scenario["appointment"],
        actor="gate",
        moment=moment,
    )
    visit = list_visits(
        database, scenario["facility"], start=moment, end=moment + timedelta(days=1)
    )[0]

    with pytest.raises(ConflictError):
        visit_charge(database, visit)


def test_a_visit_without_a_contract_cannot_be_priced(database: Database, moment: datetime) -> None:
    facility = create_facility(
        database,
        code="SOUTH",
        name="South Yard",
        timezone_name="Africa/Cairo",
        actor="amira",
        moment=moment,
    )
    carrier = create_carrier(database, code="ZETA", name="Zeta", actor="amira", moment=moment)
    record_gate_event(
        database,
        facility_id=facility.id,
        carrier_id=carrier.id,
        trailer_number="TRL-9",
        kind="arrival",
        occurred_at=moment + timedelta(hours=1),
        actor="gate",
        moment=moment,
    )
    record_gate_event(
        database,
        facility_id=facility.id,
        carrier_id=carrier.id,
        trailer_number="TRL-9",
        kind="departure",
        occurred_at=moment + timedelta(hours=30),
        actor="gate",
        moment=moment,
    )

    with pytest.raises(NotFoundError):
        draft_invoice(
            database,
            facility_id=facility.id,
            carrier_id=carrier.id,
            period_start=moment,
            period_end=moment + timedelta(days=30),
            actor="amira",
            moment=moment,
        )


def test_issuing_sets_a_due_date_and_voiding_is_recorded(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    invoice = _draft(database, scenario, moment)

    issued = issue_invoice(database, invoice.id, actor="amira", moment=moment)

    assert issued.status == "issued"
    assert issued.issued_at == moment
    assert issued.due_at == moment + timedelta(days=30)

    with pytest.raises(TransitionError):
        issue_invoice(database, invoice.id, actor="amira", moment=moment)

    voided = void_invoice(database, invoice.id, actor="amira", moment=moment)

    assert voided.status == "void"
    actions = [
        entry.action
        for entry in repositories.audit.list_for_entity(database, "invoice", invoice.id)
    ]
    assert actions == ["invoice.draft", "invoice.issue", "invoice.void"]


def test_invoice_numbers_increment_per_facility(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    first = draft_invoice(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        period_start=moment,
        period_end=moment + timedelta(days=30),
        actor="amira",
        moment=moment,
    )
    _stay(database, scenario, moment + timedelta(days=31), hours=26, trailer="TRL-2")
    second = draft_invoice(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        period_start=moment + timedelta(days=30),
        period_end=moment + timedelta(days=60),
        actor="amira",
        moment=moment,
    )

    assert (first.number, second.number) == ("NORTH-2026-00001", "NORTH-2026-00002")


def test_invoices_can_be_listed_by_carrier_and_status(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    invoice = _draft(database, scenario, moment)

    assert [row.id for row in list_invoices(database, scenario["facility"])] == [invoice.id]
    assert list_invoices(database, scenario["facility"], status="issued") == []


def test_period_validation() -> None:
    start = datetime(2026, 3, 1, tzinfo=timezone.utc)

    with pytest.raises(ValidationError):
        draft_period(start, start)
    with pytest.raises(ValidationError):
        draft_period(start, start + timedelta(days=93))
    with pytest.raises(ValidationError):
        draft_period(datetime(2026, 3, 1), start)


def test_totals_and_numbering_helpers() -> None:
    lines = (
        InvoiceLineDraft(
            appointment_id=None,
            kind="detention",
            description="a",
            quantity_minutes=60,
            unit_rate_cents=1000,
            amount_cents=1000,
        ),
        InvoiceLineDraft(
            appointment_id=None,
            kind="detention",
            description="b",
            quantity_minutes=60,
            unit_rate_cents=250,
            amount_cents=250,
        ),
    )

    assert totals(lines, 0) == (1250, 0, 1250)
    assert totals(lines, 1000) == (1250, 125, 1375)
    assert invoice_number("NORTH", 2026, 7) == "NORTH-2026-00007"

    with pytest.raises(ValidationError):
        totals(lines, -1)
    with pytest.raises(ValidationError):
        invoice_number("NORTH", 2026, 0)


def test_invoice_tax_is_the_one_rule_in_money_percent_of() -> None:
    """The tax on an invoice is asked of `money.percent_of`, not worked out again.

    A second copy of the basis-point arithmetic lived in `domain.invoicing.totals`
    as `(subtotal * rate + 5000) // 10000`. Two copies of a rounding rule is how a
    tax figure on an invoice and a tax figure on a report come to differ by a cent,
    so `totals` asks the one function that answers it.
    """

    lines = (
        InvoiceLineDraft(
            appointment_id=None,
            kind="detention",
            description="one",
            quantity_minutes=1,
            unit_rate_cents=1234,
            amount_cents=1234,
        ),
    )

    for rate in (0, 1, 700, 1250, 1400, 2000):
        subtotal, tax, total = totals(lines, rate)
        assert tax == percent_of(subtotal, rate)
        assert total == subtotal + tax


def test_invoice_transition_refuses_a_final_status(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    invoice = _draft(database, scenario, moment)
    void_invoice(database, invoice.id, actor="amira", moment=moment)
    stored = repositories.invoices.get(database, invoice.id)

    with pytest.raises(TransitionError):
        transition(stored, "issued", moment=moment)


def test_an_issued_invoice_can_be_marked_paid(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    from bayline.services.invoicing import mark_invoice_paid

    invoice = _issued(database, scenario, moment)

    paid = mark_invoice_paid(database, invoice.id, actor="amira", moment=moment)

    assert paid.status == "paid"
    actions = [
        entry.action
        for entry in repositories.audit.list_for_entity(database, "invoice", invoice.id)
    ]
    assert actions == ["invoice.draft", "invoice.issue", "invoice.pay"]


def test_a_draft_invoice_cannot_be_marked_paid(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    from bayline.services.invoicing import mark_invoice_paid

    _stay(database, scenario, moment, hours=26)
    invoice = _draft(database, scenario, moment)

    with pytest.raises(TransitionError):
        mark_invoice_paid(database, invoice.id, actor="amira", moment=moment)


def test_a_paid_invoice_cannot_be_voided(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    from bayline.services.invoicing import mark_invoice_paid

    invoice = _issued(database, scenario, moment)
    mark_invoice_paid(database, invoice.id, actor="amira", moment=moment)

    with pytest.raises(TransitionError):
        void_invoice(database, invoice.id, actor="amira", moment=moment)


def test_a_plan_matches_the_invoice_it_would_become(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)

    plan = plan_invoice(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        period_start=moment,
        period_end=moment + timedelta(days=30),
    )
    invoice = _draft(database, scenario, moment)

    assert plan.number == invoice.number
    assert plan.total_cents == invoice.total_cents
    assert len(plan.lines) == len(invoice.lines)


def test_a_plan_writes_nothing(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)

    plan_invoice(
        database,
        facility_id=scenario["facility"],
        carrier_id=scenario["carrier"],
        period_start=moment,
        period_end=moment + timedelta(days=30),
    )

    assert list_invoices(database, scenario["facility"]) == []
    actions = [entry.action for entry in repositories.audit.list_recent(database, 50)]
    assert "invoice.draft" not in actions


def test_a_plan_refuses_a_period_with_nothing_to_bill(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    with pytest.raises(ConflictError):
        plan_invoice(
            database,
            facility_id=scenario["facility"],
            carrier_id=scenario["carrier"],
            period_start=moment,
            period_end=moment + timedelta(days=30),
        )


def test_drafting_the_same_period_twice_is_refused(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    first = _draft(database, scenario, moment)

    with pytest.raises(ConflictError) as refused:
        _draft(database, scenario, moment)

    assert first.number in str(refused.value)
    assert "void it" in str(refused.value)


def test_a_void_invoice_lets_the_period_be_billed_again(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    first = _draft(database, scenario, moment)
    void_invoice(database, first.id, actor="amira", moment=moment)

    second = _draft(database, scenario, moment)

    assert second.number != first.number
    assert second.total_cents == first.total_cents


def test_an_overlapping_period_is_refused_but_the_next_month_is_not(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    _stay(database, scenario, moment, hours=26)
    _draft(database, scenario, moment)

    with pytest.raises(ConflictError):
        draft_invoice(
            database,
            facility_id=scenario["facility"],
            carrier_id=scenario["carrier"],
            period_start=moment + timedelta(days=10),
            period_end=moment + timedelta(days=40),
            actor="amira",
            moment=moment,
        )

    _stay(database, scenario, moment + timedelta(days=31), hours=26, trailer="TRL-2")
    next_month = _draft(database, scenario, moment + timedelta(days=30))
    assert next_month.total_cents == 5000


def test_settled_money_is_counted_once_and_never_clamped(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    """An over-settled invoice reads over, which is exactly what the books check needs."""

    invoice = _issued(database, scenario, moment)
    total = invoice.total_cents

    assert settled_cents(invoice, credited_cents=0, paid_cents=total) == total
    assert settled_cents(invoice, credited_cents=100, paid_cents=total) == total + 100
    assert outstanding_cents(invoice, credited_cents=100, paid_cents=total) == 0


def test_a_credit_cannot_push_a_draft_below_nothing(
    database: Database, scenario: dict[str, str], moment: datetime
) -> None:
    """The refusal is the same one wherever a credit is applied to a draft."""

    _stay(database, scenario, moment, hours=26)
    invoice = _draft(database, scenario, moment)

    assert subtotal_after_credit(invoice, 100) == invoice.subtotal_cents - 100
    with pytest.raises(ConflictError) as refused:
        subtotal_after_credit(invoice, invoice.subtotal_cents + 1)
    assert "below zero" in str(refused.value)


def test_the_term_is_a_number_of_days_and_nothing_else() -> None:
    """One rule decides the due date an invoice is issued on."""

    assert term_days(None) == DEFAULT_PAYMENT_TERM_DAYS
    assert term_days(0) == 0
    assert term_days(45) == 45
    for refused in (-1, 366, "30", True):
        with pytest.raises(ValidationError):
            term_days(refused)


def test_an_invoice_issued_on_a_term_is_due_that_many_days_later(database: Database) -> None:
    """A cash account is due the day it goes out; a long term is due later."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    void_invoice(database, invoice.id, actor="amira", moment=MOMENT)
    drafted = draft_invoice(
        database,
        facility_id=invoice.facility_id,
        carrier_id=invoice.carrier_id,
        period_start=invoice.period_start,
        period_end=invoice.period_end,
        actor="amira",
        moment=MOMENT,
    )

    issued = issue_invoice(database, drafted.id, term=0, actor="amira", moment=MOMENT)

    assert issued.due_at == MOMENT


def test_a_due_window_takes_both_ends() -> None:
    invoice = _invoice(due_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc))

    assert due_within(invoice, after=datetime(2026, 4, 15, tzinfo=timezone.utc))
    # The window compares instants, so a whole day becomes its last instant at the edge
    # the operator typed; `invoice list --due-before` does that before it asks.
    assert due_within(invoice, before=datetime(2026, 4, 15, 23, 59, 59, tzinfo=timezone.utc))
    assert not due_within(invoice, before=datetime(2026, 4, 15, tzinfo=timezone.utc))
    assert due_within(
        invoice,
        after=datetime(2026, 4, 1, tzinfo=timezone.utc),
        before=datetime(2026, 4, 30, tzinfo=timezone.utc),
    )


def test_an_invoice_outside_the_window_is_not_in_it() -> None:
    invoice = _invoice(due_at=datetime(2026, 4, 15, 12, 0, tzinfo=timezone.utc))

    assert not due_within(invoice, after=datetime(2026, 4, 16, tzinfo=timezone.utc))
    assert not due_within(invoice, before=datetime(2026, 4, 14, tzinfo=timezone.utc))


def test_an_invoice_with_no_due_date_is_in_no_window() -> None:
    invoice = _invoice(due_at=None)

    assert not due_within(invoice)
    assert not due_within(invoice, after=datetime(2026, 4, 1, tzinfo=timezone.utc))
