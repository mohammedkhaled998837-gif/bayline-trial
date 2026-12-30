"""What a run tells an operator who reads the logs, and where it tells them.

The command's answer belongs on stdout where `--json` output is read, and the
log belongs on stderr as one JSON object per line so a collector needs no
parser. These tests run real commands through the entry point, the way a cron
job or a terminal does.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from bayline.cli.app import main


def records(text: str) -> list[dict[str, object]]:
    """The log records in a stream, ignoring anything that is not JSON."""

    return [json.loads(line) for line in text.splitlines() if line.startswith("{")]


def test_a_run_logs_json_to_stderr_and_leaves_stdout_for_the_answer(
    site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BAYLINE_LOG_LEVEL", "DEBUG")
    out, err = io.StringIO(), io.StringIO()

    status = main(["--db", str(site), "--json", "facility", "list"], out=out, err=err)

    assert status == 0
    assert json.loads(out.getvalue()) == []
    entries = records(err.getvalue())
    assert [entry["event"] for entry in entries] == ["command parsed"]


def test_the_actor_and_command_ride_on_the_record(
    site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BAYLINE_LOG_LEVEL", "DEBUG")
    out, err = io.StringIO(), io.StringIO()

    main(["--db", str(site), "--actor", "amira", "facility", "list"], out=out, err=err)

    entry = records(err.getvalue())[0]
    assert entry["actor"] == "amira"
    assert entry["command"] == "facility"
    assert entry["level"] == "debug"


def test_a_quiet_run_says_nothing(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BAYLINE_LOG_LEVEL", raising=False)
    out, err = io.StringIO(), io.StringIO()

    main(["--db", str(site), "facility", "list"], out=out, err=err)

    assert err.getvalue() == ""


def test_an_unexpected_failure_is_logged_and_reported_as_internal(
    site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(database: object) -> list[object]:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr("bayline.cli.commands.facilities.list_facilities", explode)
    out, err = io.StringIO(), io.StringIO()

    status = main(["--db", str(site), "facility", "list"], out=out, err=err)

    assert status == 2
    assert "E_INTERNAL" in err.getvalue()
    failure = records(err.getvalue())[-1]
    assert failure["event"] == "command failed unexpectedly"
    assert failure["error"] == "RuntimeError"
    assert failure["actor"] == "operator"


def test_each_run_logs_to_its_own_stream(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two runs in one process must not share the first run's stream."""

    monkeypatch.setenv("BAYLINE_LOG_LEVEL", "DEBUG")
    first, second = io.StringIO(), io.StringIO()

    main(["--db", str(site), "facility", "list"], out=io.StringIO(), err=first)
    main(["--db", str(site), "facility", "list"], out=io.StringIO(), err=second)

    assert len(records(first.getvalue())) == 1
    assert len(records(second.getvalue())) == 1
