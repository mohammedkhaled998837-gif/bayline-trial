"""The credit readers stayed wired after the move.

The list, the per-invoice view and the JSON shape used to live with the writing commands.
These tests check the parser still reaches them and that the JSON row a script reads keeps
the fields it had.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.cli.app import build_parser
from bayline.cli.commands import credits_readers
from bayline.services.credits import issue_credit_note
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _credit_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "credit" in action.choices:
            group = action.choices["credit"]
            for inner in group._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the credit command group has no actions")


def test_the_list_and_the_invoice_view_reach_this_module() -> None:
    actions = _credit_actions()

    for name in ("list", "for-invoice"):
        handler = actions[name].get_default("handler")
        assert handler is not None, name
        assert handler.__module__ == credits_readers.__name__, name


def test_the_json_row_names_the_fields_it_named_before(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    note = issue_credit_note(
        database, invoice.id, amount="10.00", reason="goodwill", actor="amira", moment=MOMENT
    )

    row = credits_readers.payload(note)

    assert row["number"] == note.number
    assert row["amount_cents"] == 1000
    assert row["invoice_id"] == invoice.id
