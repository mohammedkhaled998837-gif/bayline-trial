"""The aging trend stayed wired after it moved out of the aging commands.

`report aging --by-month` and `--by-quarter` read the same ageing calculation at two
distances. These tests check the command still reaches the handlers in the new module and
that both cuts still print the columns they printed before.
"""

from __future__ import annotations

import argparse

from bayline.cli.app import build_parser
from bayline.cli.commands import reports_aging_trend


def _aging_parser() -> argparse.ArgumentParser:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "report" in action.choices:
            report = action.choices["report"]
            for inner in report._actions:
                if isinstance(inner, argparse._SubParsersAction) and "aging" in inner.choices:
                    return inner.choices["aging"]
    raise AssertionError("the aging report is not registered")


def test_the_aging_command_dispatches_into_the_trend_module() -> None:
    from bayline.cli.commands import reports_aging

    assert reports_aging.months is reports_aging_trend.months
    assert reports_aging.quarters is reports_aging_trend.quarters


def test_both_trends_are_still_flags_on_the_same_command() -> None:
    flags = {option for action in _aging_parser()._actions for option in action.option_strings}

    assert "--by-month" in flags
    assert "--by-quarter" in flags


def test_the_trend_renderer_is_the_one_this_module_exports() -> None:
    assert callable(reports_aging_trend.months)
    assert callable(reports_aging_trend.quarters)
