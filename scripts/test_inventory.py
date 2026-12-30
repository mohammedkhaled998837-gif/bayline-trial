#!/usr/bin/env python3
"""Record the guard files and the tests that protect them.

Two things have gone wrong in projects before this one: a test file was replaced
rather than added to, and it took its guards with it while every gate stayed green;
and a runbook lost a section nobody noticed because nothing read it.

This writes ``tests/inventory.json``, which :mod:`tests.unit.test_inventory` holds
the tree to: every test file that exists is listed with how many tests it holds,
and every guard file is listed with the headings it must still have. Regenerate it
after adding tests or a guard section:

    uv run python scripts/test_inventory.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "tests" / "inventory.json"

GUARDS: dict[str, tuple[str, ...]] = {
    "README.md": (
        "## What it does",
        "## Configuration",
        "## Quick start",
        "## Releases",
        "## Development",
        "## Licence",
    ),
    "docs/runbook.md": (
        "## Backup and restore",
        "## Upgrade",
        "## Reading the log",
        "## When one cheque pays several invoices",
        "## Chasing the money",
        "## Failures nobody was watching",
    ),
    "docs/command-reference.md": ("## Database", "## Registry", "## Operations"),
    "docs/money.md": (
        "## What is still owed",
        "## When an invoice is finished",
        "## What one receipt has left on it",
        "## A void",
        "## Tax on part of an invoice",
        "## The books against themselves",
    ),
}


def test_counts() -> dict[str, int]:
    """How many test functions each file declares.

    Counted from the source rather than from a pytest run, so the guard can be
    checked by the suite itself without a second collection: a file that loses a
    test function loses a line here.
    """

    counts = {
        str(path.relative_to(ROOT)): path.read_text(encoding="utf-8").count("def test_")
        for path in sorted((ROOT / "tests").rglob("test_*.py"))
        if path.name != "test_inventory.py"
    }
    if not counts:
        raise SystemExit("no test files found; refusing to write an empty inventory")
    return counts


def main() -> int:
    """Write the inventory the tests compare the tree against."""

    inventory = {
        "test_files": test_counts(),
        "guard_files": {name: list(headings) for name, headings in sorted(GUARDS.items())},
    }
    INVENTORY.write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {INVENTORY.relative_to(ROOT)}: {len(inventory['test_files'])} test files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
