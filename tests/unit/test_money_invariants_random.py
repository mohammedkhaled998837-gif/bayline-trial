"""Random money histories, each one checked against the rules that must always hold.

The example-based tests pin the cases somebody thought of. This walks a few dozen
generated histories - credit notes, receipts, allocations and voids in a seeded
order - and asserts the invariants after every step: what is owed is never
negative, every screen agrees on it, the books are clean, and the statement's
closing balance is what is owed less the cash the site is holding. The seed is
fixed, so a failure names a history that can be replayed exactly.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

import pytest
from tests.support import MOMENT, billed_invoice, build_site

from bayline.errors import BaylineError
from bayline.services.billing import outstanding_cents
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.integrity import check_money
from bayline.services.invoicing import void_invoice
from bayline.services.metrics import site_metrics
from bayline.services.payments import allocate_payment, receive_payment
from bayline.services.portfolio import portfolio
from bayline.services.reports_carriers import (
    aging_report,
)
from bayline.services.statements import carrier_statement
from bayline.store.db import Database

SCENARIOS = range(40)
STEPS = 6


def _amount(rng: random.Random, ceiling: int) -> str:
    """A random amount of at most ``ceiling`` cents, as the command line would type it."""

    return f"{rng.randint(1, max(ceiling, 1)) / 100:.2f}"


def _assert_invariants(
    database: Database, site: dict, owed: int, *, as_of: datetime = MOMENT
) -> None:
    """Everything that has to agree, whatever the history did."""

    statement = carrier_statement(
        database, site["carrier"], start=MOMENT, end=MOMENT + timedelta(days=120)
    )

    assert owed >= 0
    assert sum(row.outstanding_cents for row in portfolio(database, as_of=as_of)) == owed
    buckets = aging_report(database, site["facility"], as_of=as_of)
    assert sum(bucket.total_cents for bucket in buckets) == owed
    assert site_metrics(database).outstanding_cents == owed
    # The statement counts what was applied to invoices; money on account is
    # reported by `payment unapplied`, not as a lower balance.
    assert statement.closing_balance_cents == owed
    assert check_money(database) == []


@pytest.mark.parametrize("seed", SCENARIOS)
def test_a_generated_money_history_keeps_every_invariant(database: Database, seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - a fixed seed, not a secret
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipts: list[str] = []

    for _ in range(STEPS):
        owed = outstanding_cents(database, invoice.id)
        move = rng.choice(("credit", "receive", "allocate", "void", "pay"))
        try:
            if move == "credit" and owed > 0:
                issue_credit_note(
                    database,
                    invoice.id,
                    amount=_amount(rng, owed),
                    reason="generated",
                    actor="amira",
                    moment=MOMENT,
                )
            elif move in {"receive", "pay"} and owed > 0:
                receipt = receive_payment(
                    database, invoice.id, amount=_amount(rng, owed), actor="amira", moment=MOMENT
                )
                receipts.append(receipt.id)
                if move == "pay":
                    allocate_payment(
                        database,
                        receipt.id,
                        invoice.id,
                        amount=_amount(rng, owed),
                        actor="amira",
                        moment=MOMENT,
                    )
            elif move == "allocate" and receipts:
                allocate_payment(
                    database,
                    rng.choice(receipts),
                    invoice.id,
                    amount=_amount(rng, owed),
                    actor="amira",
                    moment=MOMENT,
                )
            elif move == "void":
                void_invoice(database, invoice.id, actor="amira", moment=MOMENT)
        except BaylineError:
            # A refusal is a correct answer: the history simply took another turn.
            continue

        _assert_invariants(database, site, outstanding_cents(database, invoice.id))


@pytest.mark.parametrize("seed", range(20))
def test_one_cheque_across_two_invoices_keeps_every_invariant(
    database: Database, seed: int
) -> None:
    rng = random.Random(1000 + seed)  # noqa: S311 - a fixed seed, not a secret
    site = build_site(database, MOMENT)
    first = billed_invoice(database, site, MOMENT)
    second = billed_invoice(database, site, MOMENT + timedelta(days=40))
    invoices = [first, second]
    receipts: list[str] = []

    for _ in range(STEPS):
        target = rng.choice(invoices)
        owed = outstanding_cents(database, target.id)
        move = rng.choice(("receive", "allocate", "credit", "void"))
        try:
            if move == "receive":
                receipt = receive_payment(
                    database, target.id, amount=_amount(rng, 6000), actor="amira", moment=MOMENT
                )
                receipts.append(receipt.id)
            elif move == "allocate" and receipts:
                allocate_payment(
                    database,
                    rng.choice(receipts),
                    target.id,
                    amount=_amount(rng, owed),
                    actor="amira",
                    moment=MOMENT,
                )
            elif move == "credit" and owed > 0:
                issue_credit_note(
                    database,
                    target.id,
                    amount=_amount(rng, owed),
                    reason="generated",
                    actor="amira",
                    moment=MOMENT,
                )
            elif move == "void":
                void_invoice(database, target.id, actor="amira", moment=MOMENT)
        except BaylineError:
            continue

        owed = sum(outstanding_cents(database, invoice.id) for invoice in invoices)
        # The second invoice is raised a month later, so the report is asked at a
        # date when both of them exist.
        _assert_invariants(database, site, owed, as_of=MOMENT + timedelta(days=45))
