"""Pruning old backups: keeping a week of copies without filling the disk.

A cron job takes a backup every night and has to delete the ones nobody needs.
The command is pointed at a prefix, so it can only ever remove the series it was
told about, and a dry run shows the list before anything goes.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli


def series(directory: Path, count: int) -> list[Path]:
    """Write ``count`` files in the backup series, oldest first."""

    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for index in range(count):
        path = directory / f"site-2026-03-0{index + 1}.db"
        path.write_text(f"backup {index}", encoding="utf-8")
        written.append(path)
    return written


def prune(directory: Path, *extra: str) -> tuple[int, str, str]:
    return bayline_cli.run(["db", "prune", "--dir", str(directory), "--match", "site-", *extra])


def test_the_oldest_backups_go_and_the_newest_stay(tmp_path: Path) -> None:
    directory = tmp_path / "backups"
    written = series(directory, 5)

    status, out, err = prune(directory, "--keep", "2")

    assert status == 0, err
    remaining = sorted(path.name for path in directory.iterdir())
    assert remaining == [written[-2].name, written[-1].name]
    assert "removed 3 backup(s), kept 2" in out


def test_a_dry_run_deletes_nothing(tmp_path: Path) -> None:
    directory = tmp_path / "backups"
    series(directory, 3)

    status, out, err = prune(directory, "--keep", "1", "--dry-run")

    assert status == 0, err
    assert len(list(directory.iterdir())) == 3
    assert "would remove" in out


def test_files_outside_the_series_are_left_alone(tmp_path: Path) -> None:
    directory = tmp_path / "backups"
    series(directory, 2)
    stranger = directory / "notes.txt"
    stranger.write_text("keep me", encoding="utf-8")

    status, _, err = prune(directory, "--keep", "1")

    assert status == 0, err
    assert stranger.exists()


def test_a_prefix_too_short_to_be_safe_is_refused(tmp_path: Path) -> None:
    directory = tmp_path / "backups"
    series(directory, 2)

    status, out, _ = bayline_cli.run(
        ["--json", "db", "prune", "--dir", str(directory), "--match", "s", "--keep", "1"]
    )

    assert status == 2
    assert json.loads(out)["code"] == "E_VALIDATION"
    assert len(list(directory.iterdir())) == 2
