"""The remittance advice adds up, or it is refused."""

from __future__ import annotations

import pytest
from tests.support import MOMENT, sample_payment

from bayline.domain.remittance import RemittanceLine, remittance
from bayline.errors import ValidationError


def _line(**changes: object) -> RemittanceLine:
    base: dict[str, object] = {
        "number": "NORTH-2026-00001",
        "invoice_total_cents": 5000,
        "applied_cents": 1500,
        "still_owed_cents": 3500,
    }
    base.update(changes)
    return RemittanceLine(**base)  # type: ignore[arg-type]


def test_the_advice_totals_what_arrived() -> None:
    advice = remittance(
        receipt=sample_payment(amount_cents=1500),
        lines=[
            _line(applied_cents=1000, still_owed_cents=4000),
            _line(number="A-2", applied_cents=500),
        ],
        unapplied_cents=0,
    )

    assert advice.applied_cents == 1500
    assert advice.reference == "TRX-9"
    assert advice.received_at == MOMENT
    assert [line.number for line in advice.lines] == ["A-2", "NORTH-2026-00001"]


def test_money_left_over_is_carried_on_the_advice() -> None:
    advice = remittance(
        receipt=sample_payment(amount_cents=2000),
        lines=[_line(applied_cents=1500)],
        unapplied_cents=500,
    )

    assert advice.applied_cents == 1500
    assert advice.unapplied_cents == 500


def test_an_advice_that_does_not_add_up_is_refused() -> None:
    with pytest.raises(ValidationError) as raised:
        remittance(
            receipt=sample_payment(amount_cents=2000),
            lines=[_line(applied_cents=1500)],
            unapplied_cents=0,
        )

    assert "add up to 1500, not the 2000 received" in str(raised.value)


def test_money_left_over_cannot_be_negative() -> None:
    with pytest.raises(ValidationError) as raised:
        remittance(
            receipt=sample_payment(amount_cents=1500),
            lines=[_line(applied_cents=2000)],
            unapplied_cents=-500,
        )

    assert "cannot be negative" in str(raised.value)


def test_an_invoice_cannot_be_settled_by_a_negative_amount() -> None:
    with pytest.raises(ValidationError) as raised:
        remittance(
            receipt=sample_payment(amount_cents=1500),
            lines=[_line(applied_cents=-100)],
            unapplied_cents=1600,
        )

    assert "negative amount" in str(raised.value)


def test_a_receipt_with_no_reference_is_named_by_its_id() -> None:
    advice = remittance(
        receipt=sample_payment(amount_cents=1500, reference=""),
        lines=[_line(applied_cents=1500)],
        unapplied_cents=0,
    )

    assert advice.reference == "pay_1"
