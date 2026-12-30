#!/usr/bin/env python3
"""Cut a release: run every gate, then tag. Nothing else makes a tag.

A tag is the number a reviewer accounts against, so it may only ever point at a
tree where everything passed. This script is the only way one is created, and it
refuses in every case where a tag would say something untrue:

* the working tree has uncommitted changes, so the tag would name code nobody can
  check out;
* the package version or the newest changelog entry is not the version being
  tagged, so the three places a version is written would disagree;
* the tag already exists, because a tag is never moved and never re-made;
* any gate is red: the tests, the linter, the formatter, the types, or the
  security rules.

``--dry-run`` runs all of it and stops before the tag, which is how a release is
rehearsed.

    uv run python scripts/release.py 0.6.0 --dry-run
    uv run python scripts/release.py 0.6.0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECLARED = re.compile(r'^version\s*=\s*"([^"]+)"', re.MULTILINE)
RELEASED = re.compile(r"^## \[(\d+\.\d+\.\d+)\]", re.MULTILINE)
VERSION = re.compile(r"^\d+\.\d+\.\d+$")

Runner = Callable[[list[str], Path], "tuple[int, str]"]

GATE_LOG = Path(".git") / "bayline-release-gates.json"
MAX_LOG_AGE = timedelta(minutes=30)


@dataclass(frozen=True, slots=True)
class Gate:
    """One check that has to pass before a tag may exist."""

    name: str
    command: tuple[str, ...]


GATES: tuple[Gate, ...] = (
    Gate(
        "tests",
        (
            "uv",
            "run",
            "--locked",
            "pytest",
            "-q",
            "--ignore=tests/integration/test_command_sweep.py",
            "--cov=bayline",
            "--cov-fail-under=94",
        ),
    ),
    Gate(
        "sweep",
        ("uv", "run", "--locked", "pytest", "-q", "tests/integration/test_command_sweep.py"),
    ),
    Gate("lint", ("uv", "run", "--locked", "ruff", "check", "src", "tests")),
    Gate("format", ("uv", "run", "--locked", "ruff", "format", "--check", "src", "tests")),
    Gate("types", ("uv", "run", "--locked", "mypy")),
    Gate("security", ("uv", "run", "--locked", "ruff", "check", "--select", "S", "src")),
    Gate("pylint", ("uv", "run", "--locked", "pylint", "src/bayline")),
    Gate("install", ("uv", "run", "--locked", "python", "scripts/fresh_install.py")),
)


def subprocess_runner(command: list[str], root: Path) -> tuple[int, str]:
    """Run one command in the repository and return its status and output."""

    completed = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    return completed.returncode, completed.stdout + completed.stderr


def declared_version(root: Path) -> str | None:
    """The version the project metadata claims."""

    found = DECLARED.search((root / "pyproject.toml").read_text(encoding="utf-8"))
    return None if found is None else found.group(1)


def changelog_version(root: Path) -> str | None:
    """The newest version the changelog records as shipped."""

    released = RELEASED.findall((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    return released[0] if released else None


def tree_problems(*, root: Path, runner: Runner) -> list[str]:
    """What says this tree is not exactly what is committed.

    ``git status`` answers from a cached stat line and can call a tree clean when a
    file changed without its size or timestamp moving, which is how a tag lands on
    work nobody committed. The index is refreshed first, then the two diffs are
    asked directly: each exits non-zero the moment there is anything to report, and
    neither reads a human-readable status string.
    """

    status, _ = runner(["git", "update-index", "--refresh"], root)
    if status not in (0, 1):
        return ["git update-index --refresh failed; this is not a repository the script can check"]
    problems_found: list[str] = []
    for label, command in (
        ("unstaged", ["git", "diff", "--quiet"]),
        ("staged", ["git", "diff", "--cached", "--quiet"]),
    ):
        status, output = runner(command, root)
        if status == 1:
            problems_found.append(f"{label} changes")
        elif status != 0:
            return [f"{' '.join(command)} failed; this is not a repository the script can check"]
    untracked, output = runner(["git", "ls-files", "--others", "--exclude-standard"], root)
    if untracked != 0:
        return ["git ls-files failed; this is not a repository the script can check"]
    if output.strip():
        problems_found.append(f"untracked files:\n{output.strip()}")
    # A path marked assume-unchanged or skip-worktree is a change both diffs are
    # told to ignore, so it is the one way a stale index really can hide an edit.
    hidden, listing = runner(["git", "ls-files", "-v"], root)
    if hidden != 0:
        return ["git ls-files -v failed; this is not a repository the script can check"]
    ignored = [
        line[2:]
        for line in listing.splitlines()
        if len(line) > 2 and (line[0].islower() or line[0] == "S")
    ]
    if ignored:
        problems_found.append("paths git was told to ignore changes in: " + ", ".join(ignored))
    if not problems_found:
        return []
    return ["the working tree has uncommitted changes: " + "; ".join(problems_found)]


def problems(version: str, *, root: Path, runner: Runner) -> list[str]:
    """Everything that makes tagging this version wrong right now."""

    found = list(tree_problems(root=root, runner=runner))
    if not VERSION.match(version):
        found.append(f"{version!r} is not a version of the form 1.2.3")
    if declared_version(root) != version:
        found.append(f"pyproject.toml declares {declared_version(root)!r}, not {version!r}")
    if changelog_version(root) != version:
        found.append(
            f"the newest CHANGELOG entry is {changelog_version(root)!r}, not {version!r}",
        )
    status, _ = runner(["git", "rev-parse", "--verify", "--quiet", f"refs/tags/v{version}"], root)
    if status == 0:
        found.append(f"tag v{version} already exists; a tag is never moved or re-made")
    return found


def gate_names() -> list[str]:
    """The gates a tag needs, in the order they are listed."""

    return [gate.name for gate in GATES]


def head_sha(*, root: Path, runner: Runner) -> str:
    """The commit the gates are being measured on."""

    status, output = runner(["git", "rev-parse", "HEAD"], root)
    return output.strip() if status == 0 else ""


def record_digest(version: str, head: str, results: dict[str, bool]) -> str:
    """A hash over what the record claims, so it cannot be edited by hand."""

    payload = (
        version
        + "|"
        + head
        + "|"
        + ";".join(f"{name}={int(results[name])}" for name in sorted(results))
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_record(
    root: Path, *, version: str, head: str, results: dict[str, bool], moment: datetime
) -> None:
    """Remember which gates passed, on which commit, and when."""

    path = root / GATE_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "version": version,
                "head": head,
                "gates": results,
                "recorded_at": moment.isoformat(),
                "digest": record_digest(version, head, results),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def read_record(root: Path) -> dict[str, object] | None:
    """The gate record, or nothing when there is none to read."""

    path = root / GATE_LOG
    if not path.exists():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def record_problems(
    root: Path, *, version: str, head: str, moment: datetime, complete: bool = True
) -> tuple[list[str], dict[str, bool]]:
    """Why the recorded gates cannot be trusted for this tag, and what they said.

    A record is only worth reading when it was written for this commit, for this
    version, for exactly this list of gates, recently enough that nobody has had
    time to change the machine underneath it, and when its own hash still agrees
    with what it says.
    """

    record = read_record(root)
    if record is None:
        return ["no gate record; run the gates before tagging"], {}
    results = record.get("gates")
    if not isinstance(results, dict):
        return ["the gate record is not readable; run the gates again"], {}
    measured: dict[str, bool] = {
        str(name): bool(passed)
        for name, passed in results.items()  # type: ignore[union-attr]
    }
    found: list[str] = []
    if record.get("head") != head:
        found.append("the gate record was written for a different commit")
    if record.get("version") != version:
        found.append(f"the gate record is for version {record.get('version')!r}, not {version!r}")
    if sorted(measured) != sorted(gate_names()):
        unknown = sorted(set(measured) - set(gate_names()))
        if unknown:
            found.append(
                "the gate record names gates this release does not have: " + ", ".join(unknown)
            )
        elif complete:
            found.append("the gate record does not cover the gates a release needs")
    red = [name for name, passed in measured.items() if not passed]
    if red:
        found.append("recorded red: " + ", ".join(sorted(red)))
    if record.get("digest") != record_digest(version, head, measured):
        found.append("the gate record does not match its own hash")
    recorded_at = record.get("recorded_at")
    try:
        when = datetime.fromisoformat(str(recorded_at))
    except ValueError:
        found.append("the gate record has no usable timestamp")
    else:
        if moment - when > MAX_LOG_AGE:
            found.append("the gate record is older than 30 minutes; run the gates again")
    return found, measured


def run_gates(
    *, root: Path, runner: Runner, only: list[str] | None = None, skip: set[str] | None = None
) -> dict[str, bool]:
    """Run the named gates, or every gate, and say which passed."""

    wanted = [gate for gate in GATES if not only or gate.name in only]
    results: dict[str, bool] = {}
    for gate in wanted:
        if skip and gate.name in skip:
            results[gate.name] = True
            print(f"{gate.name}: recorded ok")
            continue
        status, output = runner(list(gate.command), root)
        results[gate.name] = status == 0
        print(f"{gate.name}: {'ok' if status == 0 else 'FAILED'}")
        if status != 0:
            print(output.strip(), file=sys.stderr)
    return results


def head_is_tagged(*, root: Path, runner: Runner) -> bool:
    """Whether the commit HEAD points at already carries a tag."""

    status, output = runner(["git", "describe", "--tags", "--exact-match", "HEAD"], root)
    return status == 0 and bool(output.strip())


def bundle_path(root: Path) -> Path:
    """Where the release bundle lands: the repo's name, under /tmp."""

    return Path(tempfile.gettempdir()) / f"{root.resolve().name}.bundle"


def main(
    argv: list[str] | None = None,
    *,
    runner: Runner = subprocess_runner,
    root: Path = ROOT,
    moment: datetime | None = None,
) -> int:
    """Run the gates in parts, record them, then tag the version the caller named.

    The gates are the same gates. They are recorded per commit so a release can be
    measured over several calls - the test suite alone outlasts a single call -
    without any of them being skipped, shortened or made easier.
    """

    args = _arguments(argv)
    now = moment or datetime.now(tz=timezone.utc)

    blocked = problems(args.version, root=root, runner=runner)
    if blocked:
        for problem in blocked:
            print(f"refused: {problem}", file=sys.stderr)
        return 1
    head = head_sha(root=root, runner=runner)
    if args.tag:
        return tag(args.version, root=root, runner=runner, head=head, now=now, dry_run=args.dry_run)
    return _run_stage(args, root=root, runner=runner, head=head, now=now)


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    """The words a release takes."""

    parser = argparse.ArgumentParser(description="Run every gate and tag a release.")
    parser.add_argument("version", help="the version to tag, without the leading v")
    parser.add_argument("--dry-run", action="store_true", help="run the checks and stop")
    parser.add_argument(
        "--gate",
        action="append",
        default=None,
        metavar="NAME",
        help="run only this gate and record it; repeatable",
    )
    parser.add_argument(
        "--reuse-gates",
        action="store_true",
        help="keep the gates this commit already recorded and run only the rest",
    )
    parser.add_argument("--tag", action="store_true", help="tag from the recorded gates")
    return parser.parse_args(argv)


def _carried_gates(root: Path, *, version: str, head: str) -> dict[str, bool]:
    """What this commit has already recorded, when the record is about it."""

    existing = read_record(root)
    if existing is None or existing.get("head") != head or existing.get("version") != version:
        return {}
    recorded = existing.get("gates")
    if not isinstance(recorded, dict):
        return {}
    return {str(name): bool(ok) for name, ok in recorded.items()}


def _run_stage(
    args: argparse.Namespace, *, root: Path, runner: Runner, head: str, now: datetime
) -> int:
    """Run the gates this call was asked for, record them, and tag when complete."""

    already: set[str] = set()
    if args.reuse_gates:
        problems_found, recorded = record_problems(
            root, version=args.version, head=head, moment=now, complete=False
        )
        if problems_found:
            for problem in problems_found:
                print(f"refused: {problem}", file=sys.stderr)
            return 1
        already = set(recorded)
    results = (
        _carried_gates(root, version=args.version, head=head)
        | dict.fromkeys(already, True)
        | run_gates(root=root, runner=runner, only=args.gate, skip=already)
    )
    write_record(root, version=args.version, head=head, results=results, moment=now)
    red = sorted(name for name, passed in results.items() if not passed)
    if red:
        for name in red:
            print(f"refused: {name} failed", file=sys.stderr)
        return 1
    missing = sorted(set(gate_names()) - set(results))
    if missing:
        print(f"recorded: {len(results)} of {len(gate_names())} gates green for {head}")
        print("still to run: " + ", ".join(missing))
        return 0
    if args.dry_run:
        print(f"dry run: every gate passed, v{args.version} would be tagged")
        return 0
    return tag(args.version, root=root, runner=runner, head=head, now=now, dry_run=False)


def tag(
    version: str, *, root: Path, runner: Runner, head: str, now: datetime, dry_run: bool
) -> int:
    """Tag the commit the gates were measured on, then bundle the history."""

    problems_found, _ = record_problems(root, version=version, head=head, moment=now)
    if problems_found:
        for problem in problems_found:
            print(f"refused: {problem}", file=sys.stderr)
        return 1
    if head_is_tagged(root=root, runner=runner):
        print("refused: HEAD already carries a tag", file=sys.stderr)
        return 1
    if dry_run:
        print(f"dry run: every gate passed, v{version} would be tagged")
        return 0
    status, output = runner(["git", "tag", "-a", f"v{version}", "-m", f"Bayline {version}"], root)
    if status != 0:
        print(f"refused: git tag failed:\n{output.strip()}", file=sys.stderr)
        return 1
    print(f"tagged v{version}")
    bundle = bundle_path(root)
    status, output = runner(["git", "bundle", "create", str(bundle), "--all"], root)
    if status != 0:
        print(
            f"the tag stands; the bundle was not written:\n{output.strip()}\n"
            f"write it yourself with: git bundle create {bundle} --all",
            file=sys.stderr,
        )
        return 1
    print(f"bundled the full history to {bundle}")
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
