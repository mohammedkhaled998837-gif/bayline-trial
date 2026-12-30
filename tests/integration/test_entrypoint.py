"""The program as an operator starts it, not as a function tests call.

Every other test in this suite calls ``main(argv)`` in process. That is fast and
it hides whatever only exists at the real entry point: a missing ``__main__``, an
exit status the shell never sees, a console script that swallows it. These tests
start the program the way the shell does, through both routes, and compare them.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bayline import __version__

ROOT = Path(__file__).resolve().parents[2]
CONSOLE_SCRIPT = Path(sys.executable).with_name("bayline")
ENV_PREFIX = "BAYLINE_"


def start(
    prefix: list[str], *words: str, db: Path | None = None
) -> subprocess.CompletedProcess[str]:
    """Start the program with the given entry point and hand back what the shell sees."""

    environment = {
        key: value for key, value in os.environ.items() if not key.startswith(ENV_PREFIX)
    }
    arguments = [*prefix, *(["--db", str(db)] if db is not None else []), *words]
    return subprocess.run(  # noqa: S603 - the arguments are the test's own
        arguments,
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        cwd=ROOT,
    )


def run_module(*words: str, db: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Start the program as ``python -m bayline``."""

    return start([sys.executable, "-m", "bayline"], *words, db=db)


def run_console(*words: str, db: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Start the program through the installed console script."""

    return start([str(CONSOLE_SCRIPT)], *words, db=db)


def add_north(db: Path) -> subprocess.CompletedProcess[str]:
    """Register the one facility these tests share."""

    return run_module(
        "facility",
        "add",
        "--code",
        "NORTH",
        "--name",
        "North Dock",
        "--timezone",
        "Africa/Cairo",
        db=db,
    )


def initialized(tmp_path: Path) -> Path:
    """A database created the way an operator creates one."""

    database = tmp_path / "site.db"
    created = run_module("db", "init", "--path", str(database))
    assert created.returncode == 0, created.stderr
    return database


@pytest.mark.skipif(not CONSOLE_SCRIPT.exists(), reason="console script is not installed")
def test_both_entry_points_print_the_same_version() -> None:
    module = run_module("--version")
    console = run_console("--version")

    assert module.returncode == 0, module.stderr
    assert console.returncode == 0, console.stderr
    assert module.stdout.strip() == console.stdout.strip() == f"bayline {__version__}"


@pytest.mark.skipif(not CONSOLE_SCRIPT.exists(), reason="console script is not installed")
def test_both_entry_points_refuse_a_missing_database_the_same_way(tmp_path: Path) -> None:
    absent = tmp_path / "absent.db"
    module = run_module("facility", "list", db=absent)
    console = run_console("facility", "list", db=absent)

    assert module.returncode == console.returncode == 2
    assert module.stderr == console.stderr
    assert "does not exist" in module.stderr


def test_a_whole_flow_through_the_real_entry_point(tmp_path: Path) -> None:
    database = initialized(tmp_path)

    added = add_north(database)
    assert added.returncode == 0, added.stderr

    listed = run_module("--json", "facility", "list", db=database)
    assert listed.returncode == 0, listed.stderr
    assert [row["code"] for row in json.loads(listed.stdout)] == ["NORTH"]


def test_a_refusal_reaches_the_shell_as_a_status(tmp_path: Path) -> None:
    database = initialized(tmp_path)
    assert add_north(database).returncode == 0

    again = add_north(database)

    assert again.returncode == 1
    assert again.stderr.startswith("E_CONFLICT")


def test_a_word_the_parser_does_not_know_leaves_a_failing_status(tmp_path: Path) -> None:
    database = initialized(tmp_path)

    refused = run_module("facility", "nonsense", db=database)

    # argparse exits by itself here, so this is the path where a swallowed status
    # would turn a bad command line into a green build.
    assert refused.returncode == 2
    assert "invalid choice" in refused.stderr
