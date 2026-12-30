"""The load profile stayed wired to its own module after the move.

`report peak` and `report peak --by-weekday` were pulled out of `cli/commands/reports_yard.py`.
The parser still has to reach both handlers, and the weekday split still has to be a flag on
the same command, so these tests read the built parser.
"""

from __future__ import annotations

import argparse

from bayline.cli.app import build_parser
from bayline.cli.commands import reports_yard_peak


def _report_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "report" in action.choices:
            report = action.choices["report"]
            for inner in report._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the report command group has no actions")


def test_the_peak_command_still_reaches_this_module() -> None:
    handler = _report_actions()["peak"].get_default("handler")

    assert handler is not None
    assert handler.__module__ == reports_yard_peak.__name__


def test_the_weekday_split_is_still_a_flag_on_peak() -> None:
    flags = {
        option for action in _report_actions()["peak"]._actions for option in action.option_strings
    }

    assert "--by-weekday" in flags
    assert "--export" in flags


def test_the_module_keeps_the_weekday_names_it_prints() -> None:
    assert reports_yard_peak.WEEKDAY_NAMES[1] == "Monday"
