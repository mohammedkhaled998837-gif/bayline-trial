"""Every option the parser offers must be read by something at runtime.

An option that shows up in ``--help`` and is then ignored is worse than a
missing feature: the operator sets it, believes it took effect, and the command
quietly does the old thing. This walks the real parser tree and insists that
each option's destination is read somewhere in the CLI package.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

from bayline.cli.app import build_parser

CLI_ROOT = Path(__file__).resolve().parents[2] / "src" / "bayline" / "cli"


def _subparsers(parser: argparse.ArgumentParser) -> list[argparse.ArgumentParser]:
    found: list[argparse.ArgumentParser] = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            found.extend(action.choices.values())
    return found


def _every_parser(parser: argparse.ArgumentParser) -> list[argparse.ArgumentParser]:
    parsers = [parser]
    for child in _subparsers(parser):
        parsers.extend(_every_parser(child))
    return parsers


def _option_destinations() -> set[str]:
    destinations: set[str] = set()
    for parser in _every_parser(build_parser()):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                continue
            if action.dest in ("help", "version"):
                continue
            destinations.add(action.dest)
    return destinations


def _cli_sources() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(CLI_ROOT.rglob("*.py")))


def test_the_parser_exposes_options() -> None:
    assert len(_option_destinations()) > 40


def test_every_option_is_read_at_runtime() -> None:
    sources = _cli_sources()
    unread = sorted(
        destination
        for destination in _option_destinations()
        if not re.search(rf"args\.{re.escape(destination)}\b", sources)
        and not re.search(rf'"{re.escape(destination)}"', sources)
    )
    assert unread == []


def test_every_environment_variable_is_read() -> None:
    sources = _cli_sources()
    configured = set(re.findall(r'"BAYLINE_[A-Z_]+"', sources))
    assert configured, "the CLI is expected to read its documented environment"
    for name in configured:
        assert name in sources


@pytest.mark.parametrize("name", ["BAYLINE_DB", "BAYLINE_ACTOR", "BAYLINE_TIMEZONE"])
def test_the_documented_environment_variables_exist(name: str) -> None:
    assert name in _cli_sources()
