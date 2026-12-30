#!/usr/bin/env python3
"""Measure duplication in the source and test trees.

Three measures, each reported against a ceiling committed in
``scripts/duplication_ceilings.json``: the share of non-blank, non-comment lines
that repeat an earlier line; the number of six-line blocks that appear more than
once; and the number of function pairs whose bodies are at least 80% similar.

This script measures. It never edits code, and a ceiling only ever ratchets
down: raising one to make a red gate green is not an option.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

BLOCK_LINES = 6
SIMILARITY_FLOOR = 0.80
CEILINGS_FILE = Path(__file__).with_name("duplication_ceilings.json")


def code_lines(path: Path) -> list[str]:
    """Non-blank, non-comment lines of one file."""

    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def duplicate_line_ratio(files: list[Path]) -> float:
    """Share of code lines that repeat an earlier line verbatim."""

    seen: Counter[str] = Counter()
    total = 0
    repeated = 0
    for path in files:
        for line in code_lines(path):
            total += 1
            if seen[line]:
                repeated += 1
            seen[line] += 1
    return 0.0 if total == 0 else repeated / total


def repeated_blocks(files: list[Path]) -> int:
    """How many distinct six-line blocks appear in more than one place."""

    blocks: Counter[tuple[str, ...]] = Counter()
    for path in files:
        lines = code_lines(path)
        for index in range(len(lines) - BLOCK_LINES + 1):
            blocks[tuple(lines[index : index + BLOCK_LINES])] += 1
    return sum(1 for count in blocks.values() if count > 1)


def function_bodies(path: Path) -> list[tuple[str, list[str]]]:
    """Function names with their bodies, split on ``def`` at any indent."""

    bodies: list[tuple[str, list[str]]] = []
    current: str | None = None
    collected: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if stripped.startswith("def "):
            if current is not None and collected:
                bodies.append((current, collected))
            current = stripped
            collected = []
        elif current is not None and stripped and not stripped.startswith("#"):
            collected.append(stripped)
    if current is not None and collected:
        bodies.append((current, collected))
    return bodies


def similar_function_pairs(files: list[Path]) -> int:
    """Pairs of functions whose bodies are at least 80% similar."""

    bodies: list[list[str]] = []
    for path in files:
        bodies.extend(body for _, body in function_bodies(path) if len(body) >= 4)
    pairs = 0
    for first, second in combinations(bodies, 2):
        if SequenceMatcher(a=first, b=second).ratio() >= SIMILARITY_FLOOR:
            pairs += 1
    return pairs


def main(argv: list[str]) -> int:
    roots = [Path(argument) for argument in argv[1:]] or [Path("src"), Path("tests")]
    files = sorted(path for root in roots for path in root.rglob("*.py"))
    if not files:
        print("no Python files found", file=sys.stderr)
        return 2
    ceilings = json.loads(CEILINGS_FILE.read_text(encoding="utf-8"))
    measured = {
        "duplicate_line_ratio": round(duplicate_line_ratio(files), 4),
        "repeated_blocks": repeated_blocks(files),
        "similar_function_pairs": similar_function_pairs(files),
    }
    failures = []
    for name, value in measured.items():
        ceiling = ceilings[name]
        state = "ok" if value <= ceiling else "OVER"
        print(f"{name}: {value} (ceiling {ceiling}) {state}")
        if value > ceiling:
            failures.append(name)
    print(f"files measured: {len(files)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
