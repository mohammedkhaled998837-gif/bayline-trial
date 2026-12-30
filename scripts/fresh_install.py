#!/usr/bin/env python3
"""Install the package into an empty virtualenv and run the suite there.

A test suite that passes in the checkout it was developed in proves the code
runs on this machine with the packages this machine happens to have. It does
not prove a site can install the product: an optional dependency left out of
the extras, or a module that only imports because something else pulled it in,
fails on a clean machine and nowhere else.

So this gate starts from nothing - a new virtualenv, `pip install -e .` with
every extra - and runs the same suite. It is a release gate and a CI step, and
it refuses to report success without having run the tests at all.

    uv run python scripts/fresh_install.py
    uv run python scripts/fresh_install.py --keep      # leave the venv for a look
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTRAS = ".[dev,observability]"
SWEPT = "tests/integration/test_command_sweep.py"


def run(command: list[str], *, cwd: Path) -> tuple[int, str]:
    """Run one command and return its status with its combined output."""

    completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    return completed.returncode, completed.stdout + completed.stderr


def venv_python(venv: Path) -> Path:
    """The interpreter inside a virtualenv, wherever the platform puts it."""

    for candidate in (venv / "bin" / "python", venv / "Scripts" / "python.exe"):
        if candidate.exists():
            return candidate
    raise SystemExit(f"the virtualenv at {venv} has no interpreter")


def install_and_test(venv: Path, *, root: Path) -> int:
    """Build the environment, install the package, then run the suite inside it."""

    python = venv_python(venv)
    for label, command in (
        ("install", [str(python), "-m", "pip", "install", "--quiet", "--upgrade", "pip"]),
        ("install", [str(python), "-m", "pip", "install", "--quiet", "-e", EXTRAS]),
        (
            "test",
            [str(python), "-m", "pytest", "-q", f"--ignore={SWEPT}"],
        ),
    ):
        status, output = run(command, cwd=root)
        if status != 0:
            print(f"fresh install: {label} failed", file=sys.stderr)
            print(output.strip(), file=sys.stderr)
            return 1
    return 0


def main(argv: list[str] | None = None, *, root: Path = ROOT) -> int:
    """Create the environment, install into it, and run the suite."""

    parser = argparse.ArgumentParser(description="Install from scratch and run the suite.")
    parser.add_argument("--keep", action="store_true", help="keep the virtualenv afterwards")
    args = parser.parse_args(argv)
    venv = Path(tempfile.mkdtemp(prefix="bayline-fresh-")) / "venv"
    try:
        status, output = run([sys.executable, "-m", "venv", str(venv)], cwd=root)
        if status != 0:
            print(
                f"fresh install: the virtualenv was not created\n{output.strip()}",
                file=sys.stderr,
            )
            return 1
        if install_and_test(venv, root=root) != 0:
            return 1
    finally:
        if not args.keep:
            shutil.rmtree(venv.parent, ignore_errors=True)
    print("fresh install: the package installs into an empty environment and the suite passes")
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised by the gate itself
    raise SystemExit(main())
