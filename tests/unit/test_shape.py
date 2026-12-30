"""The shape of the code, held to the numbers the review measures.

A file nobody can read in one sitting, a function that does five things, and a
private helper nothing calls are all the same failure in different sizes: work
that lands on the next person. These tests measure the shape of every tracked
Python file - source and tests both, because a 2,000-line test file is the same
problem - and fail when a number crosses the line.

The limits are deliberately the ones a reviewer reads the repository against,
so a green suite here means the shape is not what a reader will object to.
"""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_FILE_LINES = 800
MAX_FUNCTION_LINES = 80
MAX_COMPLEXITY = 15


def measured_files() -> list[Path]:
    """The Python files a reviewer reads: the package and the tests.

    Only these two trees are measured. A scratch file at the root of a working
    copy is not part of the product, and a shape test that failed because of one
    would be measuring the desk rather than the code.
    """

    return sorted(
        path
        for tree in ("src", "tests")
        for path in (ROOT / tree).rglob("*.py")
        if "__pycache__" not in path.parts
    )


@cache
def parsed(path: Path) -> ast.Module:
    """One file's tree, read once for every test that measures it."""

    return ast.parse(path.read_text(encoding="utf-8"))


def functions(path: Path) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Every function and method defined in one file."""

    tree = parsed(path)
    return [
        node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def complexity(node: ast.AST) -> int:
    """A cyclomatic count: one path plus every branch the function can take."""

    score = 1
    for child in ast.walk(node):
        if isinstance(
            child,
            (
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ExceptHandler,
                ast.With,
                ast.AsyncWith,
                ast.Assert,
                ast.IfExp,
            ),
        ):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            score += 1 + len(child.ifs)
    return score


def length(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """How many lines the function's body spans."""

    return (node.end_lineno or node.lineno) - node.lineno


def test_the_shape_tests_measure_both_trees() -> None:
    """A guard over nothing passes; this says the trees it reads are not empty."""

    trees = {path.relative_to(ROOT).parts[0] for path in measured_files()}

    assert trees == {"src", "tests"}
    assert len(measured_files()) > 100, "the package and its tests are more than this"


def test_no_file_is_longer_than_a_reader_will_hold() -> None:
    over = [
        (path.relative_to(ROOT), len(path.read_text(encoding="utf-8").splitlines()))
        for path in measured_files()
        if len(path.read_text(encoding="utf-8").splitlines()) > MAX_FILE_LINES
    ]

    assert over == [], f"files over {MAX_FILE_LINES} lines: {sorted(over, reverse=True)}"


def test_no_function_is_longer_than_one_screen() -> None:
    over = sorted(
        (
            (length(node), path.relative_to(ROOT), node.name)
            for path in measured_files()
            for node in functions(path)
            if length(node) > MAX_FUNCTION_LINES
        ),
        reverse=True,
    )

    assert over == [], f"functions over {MAX_FUNCTION_LINES} lines: {over}"


def test_no_function_branches_more_than_the_limit() -> None:
    over = sorted(
        (
            (complexity(node), path.relative_to(ROOT), node.name)
            for path in measured_files()
            for node in functions(path)
            if complexity(node) > MAX_COMPLEXITY
        ),
        reverse=True,
    )

    assert over == [], f"functions over complexity {MAX_COMPLEXITY}: {over}"


def test_no_private_function_is_left_without_a_caller() -> None:
    """A private name nothing mentions is code that only looks alive."""

    defined: dict[str, Path] = {}
    mentioned: set[str] = set()
    for path in measured_files():
        for node in ast.walk(parsed(path)):
            if isinstance(node, ast.Name):
                mentioned.add(node.id)
            elif isinstance(node, ast.Attribute):
                mentioned.add(node.attr)
        for node in functions(path):
            if node.name.startswith("_") and not node.name.startswith("__"):
                defined.setdefault(node.name, path)

    unused = sorted(
        (str(path.relative_to(ROOT)), name)
        for name, path in defined.items()
        if name not in mentioned
    )

    assert unused == [], f"private functions nothing calls: {unused}"
