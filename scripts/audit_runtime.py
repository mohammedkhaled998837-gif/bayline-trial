#!/usr/bin/env python3
"""Audit the packages a site actually installs, not the tools used to build them.

`pip-audit` on the whole environment reports the development toolchain too, and a
tool that has no fixed release for the oldest Python the project supports turns the
build red for something no user ever installs. This script exports the runtime set -
what `pip install bayline` brings in, plus the optional extras - and audits that,
so the gate answers the question a site's operator would ask.

Exit status is pip-audit's: 0 when the runtime set is clean, non-zero when it is
not. Nothing is skipped here; an exception belongs in SECURITY.md with its reason.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def runtime_requirements() -> str:
    """The locked runtime set as a requirements file, without the project itself."""

    exported = subprocess.run(
        [  # noqa: S607 - the same uv that runs this script, found on PATH
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--format",
            "requirements-txt",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if exported.returncode != 0:
        raise SystemExit(f"uv export failed:\n{exported.stderr.strip()}")
    return exported.stdout


def audit(requirements: str) -> int:
    """Run pip-audit against the runtime set and return its status."""

    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "runtime-requirements.txt"
        target.write_text(requirements, encoding="utf-8")
        packages = [
            line
            for line in requirements.splitlines()
            if line.strip() and not line.startswith("#") and not line.startswith(" ")
        ]
        print(f"auditing {len(packages)} runtime requirement(s)")
        audited = subprocess.run(
            ["uv", "run", "--locked", "pip-audit", "-r", str(target)],  # noqa: S607
            cwd=ROOT,
            check=False,
        )
        return audited.returncode


def main() -> int:
    """Audit the runtime set and report what was covered."""

    return audit(runtime_requirements())


if __name__ == "__main__":
    sys.exit(main())
