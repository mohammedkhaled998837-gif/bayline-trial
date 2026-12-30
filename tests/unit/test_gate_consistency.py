"""The gates in the release script and the gates in the workflows must be one set.

A gate that fails a build without stopping a tag teaches people that red is normal;
a gate that stops a tag but never runs in CI lets a commit land that could never be
released. This test reads both sides and compares them, so the two lists cannot
drift apart quietly.

Two kinds of gate are allowed, and each belongs to exactly one list:

* a local gate runs on the machine with no network and no docker, so it blocks both
  the tag and the build;
* a CI-only gate needs the network or docker, so it blocks the build and is
  deliberately not on the release machine.

``continue-on-error`` is allowed only for a gate that is red by a recorded
decision, and those names are listed here.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from scripts.release import GATES

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
RELEASE_WORKFLOW = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
RELEASE_COMMANDS = [" ".join(gate.command) for gate in GATES]

# What each local gate runs, as the fragment that has to appear on both sides.
LOCAL_GATES = {
    "tests": "--cov-fail-under=94",
    "sweep": "tests/integration/test_command_sweep.py",
    "lint": "ruff check src tests",
    "format": "ruff format --check src tests",
    "types": "mypy",
    "security": "ruff check --select S src",
    "pylint": "pylint src/bayline",
    "install": "scripts/fresh_install.py",
}

# The gates that cannot run where a tag is cut: they need the network or docker.
CI_ONLY_GATES = {
    "scripts/audit_runtime.py": "network",
    "docker build": "docker",
    "docker run": "docker",
}

# Red by a recorded decision, so it reports rather than blocks. Anything else
# marked continue-on-error is a gate somebody quietly turned off.
RECORDED_EXCEPTIONS = {"Duplication report (informational)"}


def step_names(workflow: str) -> list[str]:
    """Every named step in a workflow file, in order."""

    return re.findall(r"^\s*- name: (.+)$", workflow, flags=re.MULTILINE)


def exempted_steps(workflow: str) -> set[str]:
    """The steps whose next lines say they may fail without failing the job."""

    exempted: set[str] = set()
    current = ""
    for line in workflow.splitlines():
        named = re.match(r"^\s*- name: (.+)$", line)
        if named:
            current = named.group(1).strip()
        if "continue-on-error: true" in line and current:
            exempted.add(current)
    return exempted


def test_the_release_script_runs_exactly_the_local_gates() -> None:
    assert {gate.name for gate in GATES} == set(LOCAL_GATES)


@pytest.mark.parametrize(("gate", "fragment"), sorted(LOCAL_GATES.items()))
def test_a_local_gate_runs_in_both_places(gate: str, fragment: str) -> None:
    assert fragment in CI, f"{gate} is a release gate but does not run in CI"
    assert any(fragment in command for command in RELEASE_COMMANDS), (
        f"{gate} runs in CI but is not a release gate"
    )


@pytest.mark.parametrize(("gate", "fragment"), sorted(CI_ONLY_GATES.items()))
def test_a_ci_only_gate_stays_out_of_the_release(gate: str, fragment: str) -> None:
    assert fragment in CI, f"{gate} is declared CI-only but does not run in CI"
    assert not any(fragment in command for command in RELEASE_COMMANDS), (
        f"{gate} needs {CI_ONLY_GATES[gate]} and cannot run where a tag is cut"
    )


def test_only_a_recorded_decision_may_fail_without_failing_the_build() -> None:
    exempted = exempted_steps(CI) | exempted_steps(RELEASE_WORKFLOW)

    unrecorded = sorted(exempted - RECORDED_EXCEPTIONS)
    assert exempted <= RECORDED_EXCEPTIONS, (
        f"these steps may fail without being recorded: {unrecorded}"
    )
    assert exempted, "the recorded exception list and the workflows disagree"


def test_the_workflows_still_have_the_steps_this_guard_checks() -> None:
    names = step_names(CI)

    assert "Lint" in names
    assert "Second opinion lint" in names
    assert "pip-audit over the runtime dependencies" in names


def test_the_two_test_gates_leave_no_test_module_out() -> None:
    """What one test gate excludes, the other one runs - exactly, and nothing else.

    The suite is measured in two calls so neither outlasts the tool that runs it.
    That is only honest if the module the first call skips is the module the
    second call runs: an excluded file that no gate runs would be a test suite
    quietly getting smaller.
    """

    commands = {gate.name: " ".join(gate.command) for gate in GATES}
    excluded = {
        word.removeprefix("--ignore=")
        for word in commands["tests"].split()
        if word.startswith("--ignore=")
    }
    swept = {
        word
        for word in commands["sweep"].split()
        if word.startswith("tests/") and word.endswith(".py")
    }

    assert excluded == swept, "the excluded module and the swept module must be the same one"
    assert excluded, "the tests gate excludes nothing, so the split has drifted"
    for path in excluded:
        assert (ROOT / path).exists(), f"{path} is named by a gate but does not exist"
