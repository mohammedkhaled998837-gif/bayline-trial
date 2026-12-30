"""The program has to start before anything else can be true about it.

A duplicate `register(actions)` in a command group builds the same subparser twice, and on
Python 3.11 and later argparse refuses the second one, so the program dies on `--help` before a
single command runs. This walks the entry point the way a person does, on every command group,
and fails on the first one that cannot be built.
"""

from __future__ import annotations

import ast
import collections
import subprocess
import sys
from pathlib import Path

from bayline.cli.app import build_parser

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "src" / "bayline" / "cli"


def _register_calls(tree: ast.AST) -> list[str]:
    """Every bare ``something.register(actions)`` call in a function body, in order."""

    found: list[str] = []
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            continue
        for statement in body:
            if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
                continue
            if "register" in ast.dump(statement.value.func):
                found.append(ast.dump(statement.value.func))
    return found


def test_no_command_group_is_registered_twice() -> None:
    """The same group registered twice builds the same subparser twice.

    Python 3.10 lets the second one through and the program still runs, so a duplicate is
    invisible until the same code meets 3.11, where argparse refuses it and the program dies on
    `--help`. Reading the source catches it on every version.
    """

    twice: list[str] = []
    for path in sorted(CLI.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        counts = collections.Counter(_register_calls(tree))
        twice.extend(
            f"{path.relative_to(ROOT)}: {call}" for call, count in counts.items() if count > 1
        )

    assert twice == [], "registered twice: " + "; ".join(twice)


def test_the_program_answers_help() -> None:
    """`bayline --help` is the first thing anybody runs."""

    result = subprocess.run(
        [sys.executable, "-m", "bayline", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "usage: bayline" in result.stdout


def test_every_command_group_answers_help() -> None:
    """Every group the parser offers has to be able to print its own help."""

    parser = build_parser()
    groups = [
        action.dest
        for action in parser._actions
        if action.__class__.__name__ == "_SubParsersAction"
    ]
    assert groups, "the program offers no commands at all"
    for action in parser._actions:
        if action.__class__.__name__ != "_SubParsersAction":
            continue
        for name in action.choices:  # type: ignore[attr-defined]
            result = subprocess.run(  # noqa: S603 - the program is the thing under test
                [sys.executable, "-m", "bayline", name, "--help"],
                capture_output=True,
                text=True,
                check=False,
            )
            assert result.returncode == 0, f"{name} --help failed: {result.stderr}"


def test_the_version_prints() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "bayline", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


def test_a_second_run_against_the_same_database_works(site: Path) -> None:
    """The program is started fresh on every command, so starting twice has to be free."""

    from tests.integration.cli_support import cli

    status, _out, err = cli(site, "health")
    assert status == 0, err
    status, _out, err = cli(site, "health")
    assert status == 0, err
