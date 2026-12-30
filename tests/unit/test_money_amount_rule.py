"""One rule for "this amount has to be more than nothing", read by every money path.

A receipt, an allocation, a refund and a credit all take an amount from an operator. The
credit path used to parse and check the amount itself, which meant two copies of the same
two refusals. These tests hold every path to the same pair of answers.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from tests.support import billed_invoice, build_site

from bayline.domain.credits import draft_credit
from bayline.domain.payments import positive_cents
from bayline.errors import ValidationError
from bayline.services.credits import issue_credit_note
from bayline.services.payments import allocate_payment, receive_payment
from bayline.services.refunds import create_refund
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("amount", [0, -1, "0.00", "-5.00"])
def test_the_rule_refuses_nothing_and_less(amount: object) -> None:
    with pytest.raises(ValidationError, match="more than zero"):
        positive_cents(amount)


@pytest.mark.parametrize("amount", [None, 1.5, [], True])
def test_the_rule_refuses_what_is_not_money(amount: object) -> None:
    with pytest.raises(ValidationError, match="money value"):
        positive_cents(amount)


def test_every_money_path_gives_the_same_answer(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(database, invoice.id, amount="10.00", actor="amira", moment=MOMENT)

    with pytest.raises(ValidationError, match="more than zero"):
        draft_credit(
            amount=0,
            reason="goodwill",
            invoice=invoice,
            already_credited_cents=0,
        )
    with pytest.raises(ValidationError, match="more than zero"):
        issue_credit_note(
            database, invoice.id, amount=0, reason="goodwill", actor="amira", moment=MOMENT
        )
    with pytest.raises(ValidationError, match="more than zero"):
        create_refund(
            database, invoice.id, amount=0, reason="goodwill", actor="amira", moment=MOMENT
        )
    with pytest.raises(ValidationError, match="more than zero"):
        allocate_payment(database, receipt.id, invoice.id, amount=0, actor="amira", moment=MOMENT)
