"""The pending-dispute screens stayed wired after the move.

The pending table, its cuts and its exports used to share a module with the writes. These
tests check the command still reaches the handler, that the three shapes are still flags on
it, and that the JSON row a script reads still names the fields it named before.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.cli.app import build_parser
from bayline.cli.commands import disputes_pending
from bayline.services.disputes import open_dispute
from bayline.services.disputes_rollups import open_disputes
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _dispute_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "dispute" in action.choices:
            group = action.choices["dispute"]
            for inner in group._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the dispute command group has no actions")


def test_the_pending_command_reaches_this_module() -> None:
    handler = _dispute_actions()["pending"].get_default("handler")

    assert handler is not None
    assert handler.__module__ == disputes_pending.__name__


def test_the_two_cuts_are_still_flags_on_pending() -> None:
    flags = {
        option
        for action in _dispute_actions()["pending"]._actions
        for option in action.option_strings
    }

    assert "--by-carrier" in flags
    assert "--by-month" in flags
    assert "--export" in flags


def test_the_json_row_names_the_fields_it_named_before(database: Database) -> None:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    open_dispute(
        database,
        invoice_id=invoice.id,
        reason="hours wrong",
        actor="amira",
        moment=MOMENT,
    )
    row = open_disputes(database)[0]

    payload = disputes_pending.payload(row.dispute)

    assert payload["id"] == row.dispute.id
    assert payload["invoice_id"] == row.dispute.invoice_id
    assert payload["reason"] == "hours wrong"
