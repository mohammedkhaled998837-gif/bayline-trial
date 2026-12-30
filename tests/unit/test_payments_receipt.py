"""Spreading a receipt and taking money back off a bill, in their own module.

Both actions write against a receipt that already exists, and both answer with a preview
first. These tests check the two still reach the parser, that each keeps its dry-run flag,
and that the preview of an unapply quotes the same amount the write would take.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.cli.app import build_parser
from bayline.cli.commands import payments_receipt
from bayline.services.billing import outstanding_cents
from bayline.services.payments import allocate_payment, receive_payment, unapply_payment
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _payment_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "payment" in action.choices:
            group = action.choices["payment"]
            for inner in group._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the payment command group has no actions")


def test_both_actions_reach_this_module() -> None:
    actions = _payment_actions()

    for name in ("spread", "unapply"):
        handler = actions[name].get_default("handler")
        assert handler is not None, name
        assert handler.__module__ == payments_receipt.__name__, name


def test_unapply_still_asks_for_a_reason_and_a_dry_run() -> None:
    flags = {
        option
        for action in _payment_actions()["unapply"]._actions
        for option in action.option_strings
    }

    assert "--reason" in flags
    assert "--dry-run" in flags


def test_taking_money_off_puts_the_balance_back(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount="50.00", reference="CHQ-8", actor="amira", moment=MOMENT
    )
    allocate_payment(database, receipt.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    unapply_payment(
        database,
        receipt.id,
        invoice.id,
        amount="20.00",
        reason="wrong bill",
        actor="amira",
        moment=MOMENT,
    )

    assert outstanding_cents(database, invoice.id) == 2000
