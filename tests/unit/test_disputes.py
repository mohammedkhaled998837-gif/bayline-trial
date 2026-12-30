"""Dispute lifecycle, credit limits and audit trail."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from tests.support import book_live_visit, build_site

from bayline.domain.disputes import (
    DISPUTE_STATUSES,
    Dispute,
    accept,
    can_transition,
    draft_dispute,
    reject,
    withdraw,
)
from bayline.errors import ConflictError, TransitionError, ValidationError
from bayline.services.disputes import (
    accept_dispute,
    list_disputes,
    list_open_disputes,
    open_dispute,
    reject_dispute,
    withdraw_dispute,
)
from bayline.services.integrity import check_money
from bayline.services.invoicing import draft_invoice, issue_invoice, void_invoice
from bayline.services.payments import record_payment
from bayline.store import repositories
from bayline.store.db import Database


@pytest.fixture()
def billed(database: Database, moment: datetime) -> dict[str, str]:
    """A facility, carrier and invoice carrying one detention line."""

    site = book_live_visit(database, build_site(database, moment), moment, hours=26)
    invoice = draft_invoice(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        period_start=moment,
        period_end=moment + timedelta(days=30),
        actor="amira",
        moment=moment,
    )
    return {
        "facility": site["facility"],
        "carrier": site["carrier"],
        "invoice": invoice.id,
        "line": invoice.lines[0].id,
    }


def _open(
    database: Database,
    billed: dict[str, str],
    moment: datetime,
    *,
    reason: str = "Wrong free time",
    with_line: bool = True,
) -> object:
    """Open a dispute against the scenario invoice."""

    return open_dispute(
        database,
        invoice_id=billed["invoice"],
        invoice_line_id=billed["line"] if with_line else None,
        reason=reason,
        actor="amira",
        moment=moment,
    )


def test_draft_dispute_requires_a_reason() -> None:
    with pytest.raises(ValidationError):
        draft_dispute(invoice_id="inv_1", invoice_line_id=None, reason="   ")


def test_open_dispute_records_it_against_the_line(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    dispute = open_dispute(
        database,
        invoice_id=billed["invoice"],
        invoice_line_id=billed["line"],
        reason="Trailer left before the free time ended",
        actor="amira",
        moment=moment,
    )

    assert dispute.status == "open"
    assert repositories.disputes.get(database, dispute.id) == dispute
    entries = repositories.audit.list_for_entity(database, "dispute", dispute.id)
    assert entries[0].detail["contested_cents"] == 5000


def test_open_dispute_refuses_a_line_from_another_invoice(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    with pytest.raises(ConflictError):
        open_dispute(
            database,
            invoice_id=billed["invoice"],
            invoice_line_id="inl_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
            reason="Wrong line",
            actor="amira",
            moment=moment,
        )


def test_a_void_invoice_cannot_be_disputed(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    void_invoice(database, billed["invoice"], actor="amira", moment=moment)

    with pytest.raises(ConflictError):
        open_dispute(
            database,
            invoice_id=billed["invoice"],
            reason="Too late",
            actor="amira",
            moment=moment,
        )


def test_accepting_a_dispute_credits_no_more_than_contested(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    dispute = _open(database, billed, moment, reason="Wrong free time")

    with pytest.raises(ValidationError) as raised:
        accept_dispute(database, dispute.id, credit_cents=5001, actor="amira", moment=moment)

    assert raised.value.details[0].field == "credit_cents"

    accepted = accept_dispute(
        database,
        dispute.id,
        credit_cents=2500,
        note="Half the day credited as a goodwill gesture",
        actor="amira",
        moment=moment,
    )

    assert accepted.status == "accepted"
    assert accepted.credit_cents == 2500
    assert accepted.resolved_at == moment
    assert accepted.resolution_note == "Half the day credited as a goodwill gesture"


def test_rejecting_and_withdrawing_are_terminal(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    first = open_dispute(
        database,
        invoice_id=billed["invoice"],
        reason="Dispute one",
        actor="amira",
        moment=moment,
    )
    second = open_dispute(
        database,
        invoice_id=billed["invoice"],
        reason="Dispute two",
        actor="amira",
        moment=moment,
    )

    rejected = reject_dispute(
        database, first.id, note="The gate log is clear", actor="amira", moment=moment
    )
    withdrawn = withdraw_dispute(database, second.id, actor="amira", moment=moment)

    assert (rejected.status, rejected.credit_cents) == ("rejected", 0)
    assert (withdrawn.status, withdrawn.credit_cents) == ("withdrawn", 0)

    with pytest.raises(TransitionError):
        accept_dispute(database, first.id, credit_cents=0, actor="amira", moment=moment)


def test_open_disputes_are_listed_separately(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    first = open_dispute(
        database,
        invoice_id=billed["invoice"],
        reason="One",
        actor="amira",
        moment=moment,
    )
    second = open_dispute(
        database,
        invoice_id=billed["invoice"],
        reason="Two",
        actor="amira",
        moment=moment,
    )
    reject_dispute(database, second.id, actor="amira", moment=moment)

    assert [dispute.id for dispute in list_open_disputes(database)] == [first.id]
    assert len(list_disputes(database, billed["invoice"])) == 2


def test_transition_helpers(moment: datetime) -> None:
    dispute = Dispute(
        id="dsp_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
        invoice_id="inv_1",
        invoice_line_id=None,
        opened_at=moment,
        reason="Wrong",
        status="open",
        resolved_at=None,
        credit_cents=None,
        resolution_note=None,
    )

    assert can_transition("open", "accepted")
    assert not can_transition("accepted", "rejected")
    assert "open" in DISPUTE_STATUSES
    assert accept(dispute, credit_cents=100, note=None, moment=moment).credit_cents == 100
    assert reject(dispute, note=None, moment=moment).credit_cents == 0
    assert withdraw(dispute, moment=moment).status == "withdrawn"

    with pytest.raises(ValidationError):
        accept(dispute, credit_cents=-1, note=None, moment=moment)


def test_an_accepted_credit_lowers_the_draft_invoice(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    dispute = _open(database, billed, moment, reason="Wrong free time")

    accept_dispute(database, dispute.id, credit_cents=2500, actor="amira", moment=moment)

    invoice = repositories.invoices.get(database, billed["invoice"])
    assert invoice.subtotal_cents == 2500
    assert invoice.total_cents == 2500
    assert invoice.lines[-1].kind == "credit"
    assert invoice.lines[-1].amount_cents == -2500


def test_a_credit_on_an_issued_invoice_becomes_a_credit_note(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    issue_invoice(database, billed["invoice"], actor="amira", moment=moment)
    dispute = _open(database, billed, moment, reason="Too late", with_line=False)

    accept_dispute(database, dispute.id, credit_cents=1000, actor="amira", moment=moment)

    notes = repositories.credit_notes.list_for_invoice(database, billed["invoice"])
    assert [note.amount_cents for note in notes] == [1000]
    assert dispute.id in notes[0].reason
    stored = repositories.invoices.get(database, billed["invoice"])
    assert stored.total_cents == 5000


def test_a_zero_credit_leaves_the_invoice_alone(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    dispute = _open(database, billed, moment, reason="Goodwill only", with_line=False)

    accept_dispute(database, dispute.id, credit_cents=0, actor="amira", moment=moment)

    invoice = repositories.invoices.get(database, billed["invoice"])
    assert invoice.total_cents == 5000
    assert [line.kind for line in invoice.lines] == ["detention"]


def test_the_pending_list_can_be_asked_about_one_carrier(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    """A call about one account is not about every open dispute on the site."""

    from bayline.services.carriers import create_carrier

    dispute = _open(database, billed, moment)
    other = create_carrier(database, code="OTHER", name="Other", actor="amira", moment=moment)

    assert [row.id for row in list_open_disputes(database)] == [dispute.id]
    assert [row.id for row in list_open_disputes(database, carrier_id=billed["carrier"])] == [
        dispute.id
    ]
    assert list_open_disputes(database, carrier_id=other.id) == []


def test_accepting_a_dispute_on_a_paid_invoice_changes_nothing(
    database: Database, billed: dict[str, str], moment: datetime
) -> None:
    """The credit is refused, so the acceptance it belongs to must not stand.

    A dispute accepted for money the invoice cannot give back would leave a
    closed dispute that credited nobody.
    """

    issue_invoice(database, billed["invoice"], actor="amira", moment=moment)
    invoice = repositories.invoices.get(database, billed["invoice"])
    record_payment(
        database,
        invoice.id,
        amount=f"{invoice.total_cents // 100}.00",
        actor="amira",
        moment=moment,
    )
    dispute = _open(database, billed, moment)

    with pytest.raises(ConflictError):
        accept_dispute(database, dispute.id, credit_cents=500, actor="amira", moment=moment)

    stored = repositories.disputes.get(database, dispute.id)
    assert stored.status == "open"
    assert check_money(database) == []
