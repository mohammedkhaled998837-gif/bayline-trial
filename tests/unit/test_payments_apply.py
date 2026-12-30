"""The money-moving actions stayed wired to their handlers after the move.

Settling, spreading and unapplying were pulled out of `cli/commands/payments.py` into
their own module. The parser still has to reach them, and each one still has to take the
flags it always took, so these tests read the built parser rather than the source.
"""

from __future__ import annotations

import argparse

from bayline.cli.app import build_parser
from bayline.cli.commands import payments_apply, payments_receipt


def _payment_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "payment" in action.choices:
            payment = action.choices["payment"]
            for inner in payment._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the payment command group has no actions")


def test_every_money_moving_action_is_still_registered() -> None:
    assert {"settle", "spread", "unapply"} <= set(_payment_actions())


def test_each_action_reaches_its_handler() -> None:
    actions = _payment_actions()

    for name, module in (
        ("settle", payments_apply),
        ("spread", payments_receipt),
        ("unapply", payments_receipt),
    ):
        handler = actions[name].get_default("handler")
        assert handler is not None, name
        assert handler.__module__ == module.__name__, name


def test_the_dry_run_flag_survives_on_all_three() -> None:
    actions = _payment_actions()

    for name in ("settle", "spread", "unapply"):
        flags = {option for action in actions[name]._actions for option in action.option_strings}
        assert "--dry-run" in flags, name
        assert "--invoice" in flags or name != "unapply"
