"""The command reference must describe the command tree, not a memory of it.

Every command path and every option in ``docs/command-reference.md`` is resolved
against the parser the program actually builds, and every command the parser
offers has to appear in the reference. A flag that was renamed, a command that
was added, or a row left behind by a removal fails here before a reader meets it.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
from pathlib import Path

import pytest

from bayline.cli.app import build_parser, main

ROOT = Path(__file__).resolve().parents[2]
REFERENCE = ROOT / "docs" / "command-reference.md"
README = ROOT / "README.md"
GLOBAL_OPTIONS = {"--db", "--actor", "--timezone", "--json", "--version"}
SPAN = re.compile(r"`([^`]+)`")
PUNCTUATION = "[](),."


def documented_commands() -> list[tuple[str, list[str]]]:
    """Each documented command, with the tokens the row is written with."""

    rows: list[tuple[str, list[str]]] = []
    for span in SPAN.findall(REFERENCE.read_text(encoding="utf-8")):
        for alternative in span.split(" / "):
            tokens = [token.strip(PUNCTUATION) for token in alternative.split()]
            tokens = [token for token in tokens if token]
            if tokens:
                rows.append((alternative, tokens))
    return rows


def readme_commands() -> list[tuple[str, list[str]]]:
    """Every ``bayline ...`` line in the README's shell examples."""

    rows: list[tuple[str, list[str]]] = []
    for line in README.read_text(encoding="utf-8").splitlines():
        stripped = line.strip().rstrip("\\")
        if not stripped.startswith("bayline "):
            continue
        tokens = [
            token.strip(PUNCTUATION)
            for token in stripped.split()[1:]
            if not token.startswith(("$", "<", "\\"))
        ]
        tokens = [token for token in tokens if token]
        if tokens:
            rows.append((stripped, tokens))
    return rows


def path_words(tokens: list[str]) -> list[str]:
    """The words that name a command, stopping at the first option or placeholder."""

    words: list[str] = []
    for token in tokens:
        if token.startswith("-"):
            break
        words.append(token)
    return words


def options(tokens: list[str]) -> list[str]:
    """Every option the row mentions."""

    return [token for token in tokens if token.startswith("--")]


def parser_tree(parser: argparse.ArgumentParser) -> dict[tuple[str, ...], argparse.ArgumentParser]:
    """Every command path in the tree, with the parser that holds its options."""

    tree: dict[tuple[str, ...], argparse.ArgumentParser] = {(): parser}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                for path, node in parser_tree(child).items():
                    tree[(name, *path)] = node
    return tree


def resolve(
    words: list[str], tree: dict[tuple[str, ...], argparse.ArgumentParser]
) -> tuple[tuple[str, ...], argparse.ArgumentParser] | tuple[None, None]:
    """The longest command path the words name, and its parser."""

    for length in range(len(words), 0, -1):
        path = tuple(words[:length])
        if path in tree:
            return path, tree[path]
    return None, None


def test_the_reference_matches_the_command_tree() -> None:
    assert problems(documented_commands()) == []


def test_every_command_is_documented() -> None:
    tree = parser_tree(build_parser())
    documented = {
        tuple(path_words(tokens)[: len(path)])
        for _, tokens in documented_commands()
        if (path := resolve(path_words(tokens), tree)[0]) is not None
    }
    undocumented = [
        " ".join(path)
        for path, node in tree.items()
        if path and is_leaf(node) and path not in documented
    ]

    assert undocumented == []


def test_every_documented_command_answers_for_itself() -> None:
    """Each documented command runs through the real entry point and explains itself."""

    tree = parser_tree(build_parser())
    paths = sorted(
        {
            path
            for _, tokens in documented_commands()
            if (path := resolve(path_words(tokens), tree)[0]) is not None
        }
    )
    assert len(paths) == len([path for path, node in tree.items() if path and is_leaf(node)])

    for path in paths:
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), pytest.raises(SystemExit) as stopped:
            main([*path, "--help"], out=io.StringIO(), err=io.StringIO())
        assert stopped.value.code == 0, path
        assert "usage:" in printed.getvalue(), path


def test_the_readme_examples_name_real_commands() -> None:
    rows = readme_commands()

    assert rows, "the README has no command examples to check"
    assert problems(rows) == []


def test_a_renamed_flag_is_reported_as_drift() -> None:
    """The check has teeth: a row the parser cannot honour is caught."""

    rows = [("invoice document --id --nonsense", ["invoice", "document", "--id", "--nonsense"])]

    assert problems(rows) == ["invoice document --id --nonsense: --nonsense"]


def test_a_removed_command_is_reported_as_drift() -> None:
    rows = [("report gone --facility", ["report", "gone", "--facility"])]

    assert problems(rows) == ["report gone --facility: no such command"]


def _names_a_command(
    tokens: list[str], tree: dict[tuple[str, ...], argparse.ArgumentParser]
) -> bool:
    words = path_words(tokens)
    return bool(words) and words[0] in {path[0] for path in tree if path}


def problems(rows: list[tuple[str, list[str]]]) -> list[str]:
    """Everything the parser cannot honour in a set of documented rows."""

    tree = parser_tree(build_parser())
    found: list[str] = []
    for text, tokens in rows:
        if not _names_a_command(tokens, tree):
            continue
        path, node = resolve(path_words(tokens), tree)
        if path is None or len(path) != len(path_words(tokens)):
            found.append(f"{text}: no such command")
            continue
        allowed = set(GLOBAL_OPTIONS)
        for action in node._actions:
            allowed.update(action.option_strings)
        found.extend(f"{text}: {option}" for option in options(tokens) if option not in allowed)
    return found


def is_leaf(node: argparse.ArgumentParser) -> bool:
    """A command that does the work rather than grouping others."""

    return not any(isinstance(action, argparse._SubParsersAction) for action in node._actions)
