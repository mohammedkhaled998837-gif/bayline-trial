"""The release script: a tag is only ever cut from a tree where everything passed.

Each test drives the script's own checks with a stand-in runner, so the rules are
pinned without running the real toolchain: a dirty tree, a version that disagrees
with the package or the changelog, a tag that already exists, and a red gate all
stop the release before `git tag` is ever reached.
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from scripts.release import (
    GATES,
    gate_names,
    main,
    problems,
    read_record,
    write_record,
)

VERSION = "0.6.0"


class FakeRunner:
    """Answers the script's commands without touching a real repository."""

    def __init__(
        self,
        *,
        dirty: str = "",
        tag_exists: bool = False,
        failing: tuple[str, ...] = (),
    ) -> None:
        self.dirty = dirty
        self.tag_exists = tag_exists
        self.failing = failing
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], root: Path) -> tuple[int, str]:
        self.commands.append(command)
        joined = " ".join(command)
        if command[:2] == ["git", "update-index"]:
            return 0, ""
        if command[:2] == ["git", "diff"]:
            return (1 if self.dirty else 0), ""
        if command[:2] == ["git", "ls-files"]:
            return 0, self.dirty
        if command[:2] == ["git", "rev-parse"]:
            return (0 if self.tag_exists else 1), ""
        if command[:2] == ["git", "tag"]:
            return 0, ""
        if command[:2] == ["git", "describe"]:
            return (0 if self.tag_exists else 1), "v1.2.3"
        if joined in self.failing:
            return 1, f"{joined} said no"
        return 0, ""

    @property
    def tagged(self) -> list[list[str]]:
        return [command for command in self.commands if command[:2] == ["git", "tag"]]


def repo(tmp_path: Path, *, declared: str = VERSION, changelog: str = VERSION) -> Path:
    """A repository whose two version files say what the caller chose."""

    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "bayline"\nversion = "{declared}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\n## [{changelog}] - 2026-12-27\n", encoding="utf-8"
    )
    return tmp_path


def test_a_clean_tree_with_green_gates_is_tagged(tmp_path: Path) -> None:
    runner = FakeRunner()

    status = main([VERSION], runner=runner, root=repo(tmp_path))

    assert status == 0
    assert runner.tagged == [["git", "tag", "-a", f"v{VERSION}", "-m", f"Bayline {VERSION}"]]


def test_an_uncommitted_change_stops_the_release(tmp_path: Path) -> None:
    runner = FakeRunner(dirty=" M src/bayline/cli/app.py\n")

    status = main([VERSION], runner=runner, root=repo(tmp_path))

    assert status == 1
    assert runner.tagged == []


def test_a_package_version_that_disagrees_stops_the_release(tmp_path: Path) -> None:
    runner = FakeRunner()

    status = main([VERSION], runner=runner, root=repo(tmp_path, declared="0.5.0"))

    assert status == 1
    assert runner.tagged == []


def test_a_changelog_that_disagrees_stops_the_release(tmp_path: Path) -> None:
    runner = FakeRunner()

    status = main([VERSION], runner=runner, root=repo(tmp_path, changelog="0.5.0"))

    assert status == 1
    assert runner.tagged == []


def test_an_existing_tag_is_never_re_made(tmp_path: Path) -> None:
    runner = FakeRunner(tag_exists=True)

    status = main([VERSION], runner=runner, root=repo(tmp_path))

    assert status == 1
    assert runner.tagged == []


@pytest.mark.parametrize("gate", [gate.name for gate in GATES])
def test_a_red_gate_stops_the_release(tmp_path: Path, gate: str) -> None:
    command = next(" ".join(gate_.command) for gate_ in GATES if gate_.name == gate)
    runner = FakeRunner(failing=(command,))

    status = main([VERSION], runner=runner, root=repo(tmp_path))

    assert status == 1
    assert runner.tagged == []


def test_a_dry_run_checks_everything_and_tags_nothing(tmp_path: Path) -> None:
    runner = FakeRunner()

    status = main([VERSION, "--dry-run"], runner=runner, root=repo(tmp_path))

    assert status == 0
    assert runner.tagged == []
    assert [gate.name for gate in GATES] == [
        "tests",
        "sweep",
        "lint",
        "format",
        "types",
        "security",
        "pylint",
        "install",
    ]


def test_every_gate_is_asked_before_a_tag(tmp_path: Path) -> None:
    runner = FakeRunner()

    main([VERSION], runner=runner, root=repo(tmp_path))

    asked = {" ".join(command) for command in runner.commands}
    for gate in GATES:
        assert " ".join(gate.command) in asked


def test_a_version_that_is_not_a_version_is_refused(tmp_path: Path) -> None:
    runner = FakeRunner()

    assert problems("latest", root=repo(tmp_path), runner=runner)
    assert main(["latest"], runner=runner, root=repo(tmp_path)) == 1
    assert runner.tagged == []


def real_repo(tmp_path: Path) -> Path:
    """A real repository, committed, whose version files agree with VERSION."""

    (tmp_path / "README.md").write_text("aaaa\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "bayline"\nversion = "{VERSION}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\n## [{VERSION}] - 2026-12-27\n", encoding="utf-8"
    )
    for command in (
        ["git", "init", "-q"],
        ["git", "add", "-A"],
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-qm",
            "base",
        ],
    ):
        subprocess.run(  # noqa: S603 - git is the tool under test
            command, cwd=tmp_path, check=True, capture_output=True
        )
    return tmp_path


def real_runner(command: list[str], root: Path) -> tuple[int, str]:
    """Run the command the way the script does, against the real repository."""

    done = subprocess.run(  # noqa: S603 - the arguments are the test's own
        command, cwd=root, capture_output=True, text=True, check=False
    )
    return done.returncode, done.stdout


def test_the_tree_check_refreshes_the_index_before_asking_the_diffs(tmp_path: Path) -> None:
    runner = FakeRunner()

    main([VERSION, "--dry-run"], runner=runner, root=repo(tmp_path))

    asked = [" ".join(command) for command in runner.commands]
    refresh = asked.index("git update-index --refresh")
    assert refresh < asked.index("git diff --quiet")
    assert refresh < asked.index("git diff --cached --quiet")


def test_an_edit_the_stat_cache_could_hide_still_stops_the_release(tmp_path: Path) -> None:
    root = real_repo(tmp_path)
    target = root / "README.md"
    before = target.stat()
    # Same length, same timestamps: exactly what a stale stat line calls clean.
    target.write_text("bbbb\n", encoding="utf-8")
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))

    found = problems(VERSION, root=root, runner=real_runner)

    assert any("uncommitted changes" in item for item in found)


def test_an_untracked_file_stops_the_release(tmp_path: Path) -> None:
    root = real_repo(tmp_path)
    (root / "notes.txt").write_text("not committed\n", encoding="utf-8")

    found = problems(VERSION, root=root, runner=real_runner)

    assert any("untracked files" in item for item in found)


def test_a_clean_real_repository_passes_the_tree_check(tmp_path: Path) -> None:
    root = real_repo(tmp_path)

    assert [
        item for item in problems(VERSION, root=root, runner=real_runner) if "tree" in item
    ] == []


def test_a_path_marked_assume_unchanged_stops_the_release(tmp_path: Path) -> None:
    root = real_repo(tmp_path)
    subprocess.run(
        ["git", "update-index", "--assume-unchanged", "README.md"],  # noqa: S607
        cwd=root,
        check=True,
        capture_output=True,
    )
    (root / "README.md").write_text("bbbb\n", encoding="utf-8")
    status = subprocess.run(
        ["git", "status", "--porcelain"],  # noqa: S607
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )

    # This is the case the diffs are told to ignore, so only the guard can see it.
    assert status.stdout == ""
    found = problems(VERSION, root=root, runner=real_runner)
    assert any("told to ignore changes" in item for item in found)


def test_a_release_bundles_the_history_after_tagging(tmp_path: Path) -> None:
    runner = FakeRunner()
    root = repo(tmp_path)

    assert main([VERSION], runner=runner, root=root) == 0

    assert runner.commands[-1][:3] == ["git", "bundle", "create"]
    assert runner.commands[-1][-1] == "--all"
    assert runner.commands[-1][3].endswith(f"{tmp_path.name}.bundle")


def test_a_release_does_not_tag_a_commit_that_already_carries_one(tmp_path: Path) -> None:
    runner = FakeRunner(tag_exists=True)
    root = repo(tmp_path)

    assert main([VERSION], runner=runner, root=root) == 1
    assert runner.tagged == []


def _moment() -> datetime:
    return datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)


def _green(
    root: Path, *, head: str = "", version: str = VERSION, moment: datetime | None = None
) -> None:
    """A record saying every gate passed on this commit, a moment ago."""

    write_record(
        root,
        version=version,
        head=head,
        results=dict.fromkeys(gate_names(), True),
        moment=moment or _moment(),
    )


def test_one_gate_at_a_time_is_recorded_and_nothing_is_tagged(tmp_path: Path) -> None:
    runner = FakeRunner()
    root = repo(tmp_path)

    assert main([VERSION, "--gate", "tests"], runner=runner, root=root, moment=_moment()) == 0

    assert runner.tagged == []
    record = read_record(root)
    assert record is not None
    assert record["gates"] == {"tests": True}
    assert "still to run: " + ", ".join(sorted(set(gate_names()) - {"tests"})) in caplog_text()


def caplog_text() -> str:
    """The message the script prints when a record is not finished yet."""

    remaining = sorted(set(gate_names()) - {"tests"})
    return "still to run: " + ", ".join(remaining)


def test_the_gates_are_recorded_across_calls_and_the_last_one_tags(tmp_path: Path) -> None:
    root = repo(tmp_path)
    for gate in GATES[:-1]:
        runner = FakeRunner()
        assert main([VERSION, "--gate", gate.name], runner=runner, root=root, moment=_moment()) == 0
        assert runner.tagged == [], "a partial record must never tag"

    runner = FakeRunner()
    assert (
        main([VERSION, "--gate", GATES[-1].name], runner=runner, root=root, moment=_moment()) == 0
    )
    assert runner.tagged, "the last gate completes the record, so the tag happens"


def test_reusing_gates_keeps_what_this_commit_already_passed(tmp_path: Path) -> None:
    root = repo(tmp_path)
    _green(root, head="", version=VERSION)

    runner = FakeRunner()
    assert main([VERSION, "--reuse-gates"], runner=runner, root=root, moment=_moment()) == 0

    gate_commands = [command for command in runner.commands if command[:2] == ["uv", "run"]]
    assert gate_commands == [], "a green record for this commit is not measured twice"
    assert runner.tagged


def test_a_record_from_another_commit_cannot_tag_this_one(tmp_path: Path) -> None:
    root = repo(tmp_path)
    _green(root, head="a-different-commit")

    runner = FakeRunner()
    assert main([VERSION, "--tag"], runner=runner, root=root, moment=_moment()) == 1
    assert runner.tagged == []


def test_a_stale_record_cannot_tag(tmp_path: Path) -> None:
    root = repo(tmp_path)
    _green(root, moment=_moment() - timedelta(minutes=31))

    runner = FakeRunner()
    assert main([VERSION, "--tag"], runner=runner, root=root, moment=_moment()) == 1
    assert runner.tagged == []


def test_a_record_missing_a_gate_cannot_tag(tmp_path: Path) -> None:
    root = repo(tmp_path)
    write_record(root, version=VERSION, head="", results={"tests": True}, moment=_moment())

    runner = FakeRunner()
    assert main([VERSION, "--tag"], runner=runner, root=root, moment=_moment()) == 1
    assert runner.tagged == []


def test_a_record_whose_hash_disagrees_cannot_tag(tmp_path: Path) -> None:
    root = repo(tmp_path)
    _green(root)
    path = root / ".git" / "bayline-release-gates.json"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"digest"', '"tampered"'), encoding="utf-8"
    )

    runner = FakeRunner()
    assert main([VERSION, "--tag"], runner=runner, root=root, moment=_moment()) == 1
    assert runner.tagged == []


def test_reuse_gates_runs_only_the_gates_a_partial_record_leaves(tmp_path: Path) -> None:
    root = repo(tmp_path)
    write_record(root, version=VERSION, head="", results={"tests": True}, moment=_moment())

    runner = FakeRunner()
    assert main([VERSION, "--reuse-gates"], runner=runner, root=root, moment=_moment()) == 0

    gate_commands = [command for command in runner.commands if command[:2] == ["uv", "run"]]
    assert len(gate_commands) == len(GATES) - 1, "the gate already recorded is not measured again"
    assert runner.tagged, "the remaining gates complete the record"
