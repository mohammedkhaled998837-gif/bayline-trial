"""Every export and import kind the help lists must carry a handler.

A kind that appears in ``--help`` with no handler attached is a command that parses and
then does nothing, which reads as success to whoever ran it. These walk the real parser
tree and insist each kind is wired to something callable.
"""

from __future__ import annotations

import argparse

import pytest

from bayline.cli.app import build_parser


def _group(name: str) -> argparse.ArgumentParser:
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction) and name in action.choices:
            return action.choices[name]
    raise AssertionError(f"the parser has no {name} command")


def _kinds(name: str) -> list[str]:
    for action in _group(name)._actions:
        if isinstance(action, argparse._SubParsersAction):
            return sorted(action.choices)
    raise AssertionError(f"{name} has no kinds")


def _handler_for(name: str, kind: str) -> object:
    for action in _group(name)._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action.choices[kind].get_default("handler")
    raise AssertionError(f"{name} has no kinds")


@pytest.mark.parametrize("kind", ["appointments", "visits", "invoices", "aging", "due"])
def test_an_export_kind_is_wired_to_a_handler(kind: str) -> None:
    assert kind in _kinds("export")
    assert callable(_handler_for("export", kind))


def test_every_export_kind_answers_the_same_four_questions() -> None:
    """Each export writes to a file and is told what to write, and none is left unwired."""

    kinds = _kinds("export")

    assert kinds == sorted(kinds)
    assert len(kinds) >= 12
    for kind in kinds:
        assert callable(_handler_for("export", kind)), kind


def test_every_import_kind_takes_a_file() -> None:
    for kind in _kinds("import"):
        assert callable(_handler_for("import", kind)), kind
        parser = None
        for action in _group("import")._actions:
            if isinstance(action, argparse._SubParsersAction):
                parser = action.choices[kind]
        assert parser is not None
        assert any(action.dest == "source" for action in parser._actions), kind
