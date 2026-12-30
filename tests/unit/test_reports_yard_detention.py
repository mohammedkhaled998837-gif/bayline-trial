"""The yard-time pages stayed wired to their own module after the move.

Dwell, exposure and overstay used to live in `cli/commands/reports_yard.py`. Each one still
has to reach a handler in the new module, and exposure still has to keep the roll-up flag it
prints a second shape for.
"""

from __future__ import annotations

import argparse

from bayline.cli.app import build_parser
from bayline.cli.commands import reports_yard_detention


def _report_actions() -> dict[str, argparse.ArgumentParser]:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "report" in action.choices:
            report = action.choices["report"]
            for inner in report._actions:
                if isinstance(inner, argparse._SubParsersAction):
                    return dict(inner.choices)
    raise AssertionError("the report command group has no actions")


def test_every_yard_time_report_reaches_this_module() -> None:
    actions = _report_actions()

    for name in ("dwell", "exposure", "overstay"):
        handler = actions[name].get_default("handler")
        assert handler is not None, name
        assert handler.__module__ == reports_yard_detention.__name__, name


def test_the_dwell_report_keeps_its_month_cut_and_its_carrier_filter() -> None:
    flags = {
        option for action in _report_actions()["dwell"]._actions for option in action.option_strings
    }

    assert "--by-month" in flags
    assert "--carrier" in flags


def test_exposure_still_rolls_up_per_carrier_when_asked() -> None:
    flags = {
        option
        for action in _report_actions()["exposure"]._actions
        for option in action.option_strings
    }

    assert "--by-carrier" in flags
    assert "--as-of" in flags
