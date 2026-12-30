"""The invoice readers stayed wired after the move.

The list and the history used to live with the writing commands. These tests check the parser
still reaches them and that the day an operator names turns into its last instant, which is
what makes "due by Friday" include a bill due on Friday.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from bayline.cli.app import build_parser
from bayline.cli.commands import invoices_readers
from bayline.cli.context import Context


def _invoice_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "invoice" in action.choices:
            group = action.choices["invoice"]
            for inner in group._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the invoice command group has no actions")


def test_the_list_and_the_history_reach_this_module() -> None:
    actions = _invoice_actions()

    for name in ("list", "history"):
        handler = actions[name].get_default("handler")
        assert handler is not None, name
        assert handler.__module__ == invoices_readers.__name__, name


def test_a_named_day_ends_at_its_last_instant(database) -> None:
    context = Context(database=database, actor="amira", zone="UTC", as_json=False)

    end = invoices_readers._end_of_day(context, "2026-03-06")

    assert end == datetime(2026, 3, 6, 23, 59, 59, 999999, tzinfo=timezone.utc)
