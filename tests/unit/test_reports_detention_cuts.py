"""The detention cuts stayed wired after the move.

The report can be cut four ways and each used to live beside the plain one. These tests check
the parser still reaches the cuts, and that two cuts at once are still refused naming both.
"""

from __future__ import annotations

import argparse

from bayline.cli.app import build_parser
from bayline.cli.commands import reports_detention_cuts


def _detention_parser() -> argparse.ArgumentParser:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and "report" in action.choices:
            report = action.choices["report"]
            for inner in report._actions:
                if isinstance(inner, argparse._SubParsersAction) and "detention" in inner.choices:
                    return inner.choices["detention"]
    raise AssertionError("the detention report is not registered")


def test_every_cut_still_has_its_flag() -> None:
    flags = {option for action in _detention_parser()._actions for option in action.option_strings}

    assert {"--by-week", "--by-month", "--by-quarter", "--by-carrier"} <= flags


def test_the_cuts_are_exported_from_this_module() -> None:
    for name in ("by_week", "by_month", "by_quarter", "carrier_months"):
        assert callable(getattr(reports_detention_cuts, f"_detention_{name}"))


def test_two_cuts_at_once_are_refused() -> None:
    from bayline.cli.commands import reports_detention
    from bayline.errors import ValidationError

    args = _detention_parser().parse_args(
        [
            "--facility",
            "fac_1",
            "--start",
            "2026-03-01T00:00:00",
            "--end",
            "2026-04-01T00:00:00",
            "--by-week",
            "--by-month",
        ]
    )

    try:
        reports_detention._detention(None, args, None)  # type: ignore[arg-type]
    except ValidationError as error:
        assert "--by-week or --by-month" in str(error)
    else:  # pragma: no cover - the guard is the point of the test
        raise AssertionError("two cuts were accepted")
