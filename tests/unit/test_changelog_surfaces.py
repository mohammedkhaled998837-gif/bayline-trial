"""Every command the changelog names has to exist.

A release note that names a command is a promise: an operator reads it and types
it. One release named `payment receive` in its notes while the subcommand was
never attached to the parser, so the promise answered "invalid choice" and no test
noticed, because every test called the service instead of the command.

This reads the changelog the same way a reader does: a backticked span that starts
with a real command word and carries no options is a command, and it has to be one
the parser accepts.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests.unit.test_docs_examples import SPAN, parser_paths, top_level_commands

from bayline.cli.app import build_parser

CHANGELOG = Path(__file__).resolve().parents[2] / "CHANGELOG.md"


def changelog_commands() -> set[tuple[str, ...]]:
    """Command paths the changelog names, as tuples of words."""

    known = top_level_commands(build_parser())
    named: set[tuple[str, ...]] = set()
    for line in CHANGELOG.read_text(encoding="utf-8").splitlines():
        for span in SPAN.findall(line):
            words: list[str] = []
            for word in span.split():
                if word.startswith(("-", "[")):
                    break
                words.append(word)
            if len(words) >= 2 and words[0] in known and re.fullmatch(r"[a-z-]+", words[1]):
                named.add(tuple(words))
    return named


def test_the_changelog_names_commands_at_all() -> None:
    assert len(changelog_commands()) >= 10


def test_every_command_the_changelog_names_exists() -> None:
    available = parser_paths(build_parser())

    missing = sorted(named for named in changelog_commands() if named not in available)

    assert missing == []


def test_every_released_section_says_something() -> None:
    """A release whose section is empty tells a reader nothing shipped.

    Two sections shipped empty because the release script moved an Unreleased
    block that had nothing in it. This refuses the next one.
    """

    text = CHANGELOG.read_text(encoding="utf-8")
    sections = re.split(r"^## \[", text, flags=re.MULTILINE)[1:]
    empty = [
        section.split("]", 1)[0]
        for section in sections
        if section.split("]", 1)[0] != "Unreleased" and "###" not in section
    ]

    assert empty == []
