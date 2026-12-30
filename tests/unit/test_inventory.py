"""Nothing loses a guard quietly.

A replaced test file takes its tests with it and every gate still passes, because a
test that no longer exists cannot fail. A runbook that loses a section reads fine
and helps nobody. This holds the tree to ``tests/inventory.json``: every test file
that exists is listed, no file holds fewer tests than it did, and every guard file
still carries the headings it had.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = json.loads((ROOT / "tests" / "inventory.json").read_text(encoding="utf-8"))
TEST_FILES: dict[str, int] = INVENTORY["test_files"]
GUARD_FILES: dict[str, list[str]] = INVENTORY["guard_files"]
THIS_FILE = "tests/unit/test_inventory.py"


def present_test_files() -> set[str]:
    """Every test module in the tree, relative to the repository root."""

    return {str(path.relative_to(ROOT)) for path in (ROOT / "tests").rglob("test_*.py")} - {
        THIS_FILE
    }


def test_every_test_file_in_the_inventory_still_exists() -> None:
    missing = sorted(name for name in TEST_FILES if not (ROOT / name).exists())

    assert missing == []


def test_every_test_file_in_the_tree_is_in_the_inventory() -> None:
    unlisted = sorted(present_test_files() - set(TEST_FILES))

    assert unlisted == []


@pytest.mark.parametrize(("name", "count"), sorted(TEST_FILES.items()))
def test_a_test_file_never_holds_fewer_tests_than_it_did(name: str, count: int) -> None:
    source = (ROOT / name).read_text(encoding="utf-8")

    assert source.count("def test_") >= count


@pytest.mark.parametrize("name", sorted(GUARD_FILES))
def test_a_guard_file_keeps_every_heading_it_had(name: str) -> None:
    path = ROOT / name

    assert path.exists(), f"{name} is gone"
    text = path.read_text(encoding="utf-8")
    missing = [heading for heading in GUARD_FILES[name] if heading not in text]
    assert missing == []
