"""The version a reviewer reads first has to be the one that exists.

A package can claim a version that no tag and no changelog entry ever shipped,
and nothing in a normal test run notices: `--version` keeps printing the number
in the source. These tests tie the three places a version is written together,
so a release that forgets one of them fails here instead of in a reviewer's
first command.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from tests.integration.cli_support import run

import bayline

ROOT = Path(__file__).resolve().parents[2]
RELEASED = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)
DECLARED = re.compile(r'^version\s*=\s*"([^"]+)"', re.MULTILINE)
REQUIREMENT = re.compile(r'^\s*"([A-Za-z0-9][^"\s]*)"', re.MULTILINE)


def released_versions() -> list[str]:
    """Every version the changelog records as shipped, newest first."""

    return RELEASED.findall((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


def test_the_package_version_is_the_newest_released_one() -> None:
    assert bayline.__version__ == released_versions()[0]


def test_the_project_metadata_agrees_with_the_package() -> None:
    declared = DECLARED.search((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert declared is not None
    assert declared.group(1) == bayline.__version__


def test_the_command_prints_the_same_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        run(["--version"])

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"bayline {bayline.__version__}"


REQUIREMENT_SECTIONS = ("[project]", "[project.optional-dependencies]")


def declared_requirements() -> list[str]:
    """Every requirement string the project metadata declares, extras included.

    Read line by line rather than with a TOML parser: the package supports
    Python 3.10, where ``tomllib`` does not exist, and a test that only runs on
    the newest interpreter cannot guard a metadata file. Only the two sections
    that declare requirements are read, so a tool's own list of ignored rules
    is never mistaken for a dependency.
    """

    requirements: list[str] = []
    section = ""
    collecting = False
    for line in (ROOT / "pyproject.toml").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            section = stripped
            collecting = False
            continue
        if section not in REQUIREMENT_SECTIONS:
            continue
        if stripped.endswith("= ["):
            collecting = stripped == "dependencies = [" or section != "[project]"
            continue
        if not collecting:
            continue
        if stripped == "]":
            collecting = False
            continue
        found = REQUIREMENT.match(line)
        if found:
            requirements.append(found.group(1))
    return requirements


def test_every_declared_requirement_is_actually_a_requirement() -> None:
    requirements = declared_requirements()

    assert requirements
    assert all(">=" in requirement for requirement in requirements)
    assert "structlog" in " ".join(requirements)


def test_every_dependency_carries_an_upper_bound() -> None:
    """An open range installs tomorrow's major into a site that ships today.

    A fresh virtualenv resolves the newest release the range allows, so a
    range with no ceiling hands a site a version nobody here ever ran.
    """

    open_ranges = [item for item in declared_requirements() if "<" not in item]

    assert open_ranges == []


def test_the_error_reporter_names_the_extra_it_needs() -> None:
    from bayline.error_reporting import EXTRA

    assert EXTRA == "bayline[observability]"
    assert any("sentry-sdk" in item for item in declared_requirements())
