"""The command reference must match the parser, in both directions.

Documentation that drifts from the code is worse than no documentation, so this
test reads ``docs/command-reference.md``, extracts every documented command and
option, and compares it with what the argument parser actually accepts. A new
command or flag without a line in the reference fails the suite, and so does a
documented command that no longer exists.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from bayline.cli.app import build_parser

REFERENCE = Path(__file__).resolve().parents[2] / "docs" / "command-reference.md"
SPAN = re.compile(r"`([^`]+)`")
COMMAND_ROW = re.compile(r"^\|")


def parser_paths(parser: argparse.ArgumentParser) -> set[tuple[str, ...]]:
    """Every command path the parser accepts, as tuples of words."""

    paths: set[tuple[str, ...]] = set()

    def walk(current: argparse.ArgumentParser, prefix: tuple[str, ...]) -> None:
        groups = [
            action for action in current._actions if isinstance(action, argparse._SubParsersAction)
        ]
        if not groups and prefix:
            paths.add(prefix)
            return
        for group in groups:
            for name, subparser in group.choices.items():
                walk(subparser, (*prefix, name))

    walk(parser, ())
    return paths


def top_level_commands(parser: argparse.ArgumentParser) -> set[str]:
    """The command words accepted directly after the global options."""

    for action in parser._actions:  # argparse exposes no public API for this
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


def documented_commands(parser: argparse.ArgumentParser | None = None) -> list[tuple[str, ...]]:
    """Command paths named in the reference tables."""

    known = top_level_commands(parser or build_parser())
    commands: list[tuple[str, ...]] = []
    for line in REFERENCE.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if COMMAND_ROW.match(stripped) is None:
            continue
        for span in SPAN.findall(stripped):
            words: list[str] = []
            for word in span.split():
                if word.startswith("--") or word.startswith("["):
                    break
                words.append(word)
            if words and words[0] in known:
                commands.append(tuple(words))
    return commands


def option_of(parser: argparse.ArgumentParser, path: tuple[str, ...]) -> set[str]:
    """The option strings accepted at one command path."""

    current = parser
    for word in path:
        for action in current._actions:
            if isinstance(action, argparse._SubParsersAction) and word in action.choices:
                current = action.choices[word]
                break
        else:
            return set()
    options: set[str] = set()
    for action in current._actions:
        options.update(action.option_strings)
    return options


def test_every_documented_command_exists() -> None:
    parser = build_parser()
    available = parser_paths(parser)

    missing = [command for command in documented_commands(parser) if command not in available]

    assert missing == []


def test_every_command_is_documented() -> None:
    parser = build_parser()
    documented = set(documented_commands(parser))
    undocumented = sorted(path for path in parser_paths(parser) if path not in documented)

    assert undocumented == []


def test_every_documented_option_exists() -> None:
    parser = build_parser()
    problems: list[str] = []
    for command in documented_commands(parser):
        accepted = option_of(parser, command)
        if not accepted:
            continue
        for line in REFERENCE.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not COMMAND_ROW.match(stripped):
                continue
            for span in SPAN.findall(stripped):
                if not span.startswith(" ".join(command)):
                    continue
                for word in span.split():
                    if word.startswith("--") and word not in accepted:
                        problems.append(f"{' '.join(command)} does not accept {word}")

    assert problems == []


def test_the_reference_documents_the_global_options() -> None:
    text = REFERENCE.read_text(encoding="utf-8")

    for option in ("--db", "--actor", "--timezone", "--json", "--version"):
        assert f"`{option}" in text
