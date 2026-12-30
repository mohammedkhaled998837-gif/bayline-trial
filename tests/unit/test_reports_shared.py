"""The helpers every report command shares.

A report that can be cut two ways asks the parser one question, and the question used to be
written at each command. These tests hold the shared rule to its two answers.
"""

from __future__ import annotations

import argparse

import pytest

from bayline.cli.commands.reports_shared import one_cut, one_output
from bayline.errors import ValidationError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--by-carrier", action="store_true")
    parser.add_argument("--by-month", action="store_true")
    parser.add_argument("--by-quarter", action="store_true")
    return parser


def test_one_cut_is_let_through() -> None:
    assert one_cut(_parser().parse_args(["--by-month"]), "--by-carrier", "--by-month") is None
    assert one_cut(_parser().parse_args([]), "--by-carrier", "--by-month") is None


def test_two_cuts_are_refused_naming_both() -> None:
    with pytest.raises(ValidationError, match="--by-carrier or --by-month, not both"):
        one_cut(_parser().parse_args(["--by-carrier", "--by-month"]), "--by-carrier", "--by-month")


def test_three_cuts_are_refused_naming_all_of_them() -> None:
    with pytest.raises(ValidationError, match="--by-carrier or --by-month or --by-quarter"):
        one_cut(
            _parser().parse_args(["--by-carrier", "--by-month", "--by-quarter"]),
            "--by-carrier",
            "--by-month",
            "--by-quarter",
        )


def test_a_page_and_a_file_at_once_are_refused() -> None:
    """Both outputs write something; asking for both used to write one and drop the other."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--export", default=None, dest="export_path")

    assert one_output(parser.parse_args(["--out", "page.txt"])) is None
    with pytest.raises(ValidationError, match="--out or --export, not both"):
        one_output(parser.parse_args(["--out", "page.txt", "--export", "rows.csv"]))
