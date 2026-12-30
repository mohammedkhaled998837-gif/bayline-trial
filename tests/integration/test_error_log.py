"""The crash log end to end: a real crash lands, and `errors log` reads it back."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest

from bayline.cli.app import main
from bayline.error_reporting import ENV_VAR, LOG_ENV_VAR


def test_a_crash_is_written_where_the_reader_looks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = _site(tmp_path, monkeypatch)
    _explode(monkeypatch)

    assert main(["--db", str(site), "metrics"], out=_sink(), err=_sink()) == 2

    status, out, _ = _run(["--db", str(site), "errors", "log"])
    assert status == 0
    assert "RuntimeError" in out
    assert "the disk went away" in out


def test_the_json_side_carries_the_entry_and_the_file_it_came_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = _site(tmp_path, monkeypatch)
    _explode(monkeypatch)
    assert main(["--db", str(site), "metrics"], out=_sink(), err=_sink()) == 2

    _, out, _ = _run(["--json", "--db", str(site), "errors", "log"])

    payload = json.loads(out)
    assert payload["path"] == str(tmp_path / "site-errors.jsonl")
    assert payload["count"] == 1
    assert payload["failures"][0]["message"] == "the disk went away"


def test_a_site_that_never_crashed_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    site = _site(tmp_path, monkeypatch)

    status, out, _ = _run(["--db", str(site), "errors", "log"])

    assert status == 0
    assert "no unexpected failures recorded" in out


def test_the_environment_moves_the_log_and_the_reader_follows_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = _site(tmp_path, monkeypatch)
    elsewhere = tmp_path / "logs" / "crashes.jsonl"
    monkeypatch.setenv(LOG_ENV_VAR, str(elsewhere))
    _explode(monkeypatch)

    assert main(["--db", str(site), "metrics"], out=_sink(), err=_sink()) == 2

    assert elsewhere.exists()
    _, out, _ = _run(["--json", "--db", str(site), "errors", "log"])
    assert json.loads(out)["count"] == 1


def test_without_a_database_the_reader_says_which_selector_it_needs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BAYLINE_DB", raising=False)
    monkeypatch.delenv(LOG_ENV_VAR, raising=False)

    status, _, err = _run(["errors", "log"])

    assert status != 0
    assert "no database configured" in err


def _site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a site database with no tracker and no log override in the way."""

    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.delenv(LOG_ENV_VAR, raising=False)
    site = tmp_path / "site.db"
    assert main(["db", "init", "--path", str(site)], out=_sink(), err=_sink()) == 0
    return site


def _explode(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make one command fail the way an unexpected failure does."""

    def explode(database: object) -> object:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr("bayline.cli.commands.metrics.site_metrics", explode)


def _run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = main(argv, out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def _sink() -> Any:
    return io.StringIO()
