"""The remittance advice stayed wired after the move.

The advice list and its page used to live with the receipt screen. These tests check the
parser still reaches the command and that the advice file carries the receipts of the period
it names.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.cli.app import build_parser
from bayline.cli.commands import payment_remittances
from bayline.services.payments import allocate_payment, receive_payment
from bayline.services.payments_receipts import remittance_for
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


def test_the_remittance_command_reaches_this_module() -> None:
    handler = _payment_actions()["remittance"].get_default("handler")

    assert handler is not None
    assert handler.__module__ == payment_remittances.__name__


def test_the_advice_names_the_receipts_of_the_period(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount="50.00", reference="CHQ-7", actor="amira", moment=MOMENT
    )
    allocate_payment(database, receipt.id, invoice.id, amount="50.00", actor="amira", moment=MOMENT)

    advice = remittance_for(database, receipt.id)

    assert advice.payment_id == receipt.id
    assert advice.amount_cents == 5000
    assert [line.number for line in advice.lines] == [invoice.number]
