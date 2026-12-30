"""The audit covers what a site installs, and nothing that only builds it.

The gate exists because auditing the whole environment turned the build red for a
development tool that no site ever installs. This pins the difference: the exported
set is the runtime one, and the tools that run the build are not in it.
"""

from __future__ import annotations

import pytest
from scripts.audit_runtime import runtime_requirements

REQUIREMENTS = runtime_requirements()


def test_the_runtime_set_holds_the_package_dependencies() -> None:
    assert "structlog" in REQUIREMENTS


@pytest.mark.parametrize("tool", ["pytest", "ruff", "mypy", "pylint", "pip-audit"])
def test_the_build_toolchain_is_not_in_the_runtime_set(tool: str) -> None:
    assert tool not in REQUIREMENTS, f"{tool} builds the package; a site never installs it"


def test_the_project_itself_is_not_audited_as_a_dependency() -> None:
    assert "bayline==" not in REQUIREMENTS


def test_the_exported_set_is_pinned() -> None:
    pinned = [
        line
        for line in REQUIREMENTS.splitlines()
        if line.strip() and not line.startswith("#") and "==" in line
    ]

    assert pinned, "the runtime set came back without pins, so the audit is not repeatable"
