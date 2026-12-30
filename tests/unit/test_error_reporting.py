"""Error reporting: nothing happens without a DSN, and a real send with one."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from bayline.cli.app import main
from bayline.error_reporting import (
    DISABLED,
    ENV_VAR,
    EXTRA,
    LOG_ENV_VAR,
    MAX_LOG_BYTES,
    ErrorReportingUnavailableError,
    Reporter,
    configure,
    error_log_path,
    log_path_for,
    read_log,
)


class FakeSdk(ModuleType):
    """A stand-in for sentry_sdk that records what it was asked to do."""

    def __init__(self) -> None:
        super().__init__("sentry_sdk")
        self.inits: list[dict[str, Any]] = []
        self.captured: list[BaseException] = []
        self.flushes: list[float] = []

    def init(self, **options: Any) -> None:
        self.inits.append(options)

    def capture_exception(self, error: BaseException) -> None:
        self.captured.append(error)

    def flush(self, timeout: float | None = None) -> None:
        self.flushes.append(timeout or 0.0)


def test_an_empty_dsn_never_imports_the_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(sys.modules, "sentry_sdk", raising=False)

    reporter = configure(None)

    assert reporter is DISABLED
    assert reporter.enabled is False
    assert "sentry_sdk" not in sys.modules


def test_an_empty_dsn_does_not_even_look_for_the_sdk() -> None:
    def refuse(name: str) -> ModuleType:
        raise AssertionError(f"imported {name} without a DSN")

    assert configure("", importer=refuse).enabled is False


def test_a_dsn_initialises_the_sdk_once() -> None:
    sdk = FakeSdk()

    reporter = configure("https://key@example.invalid/1", release="0.1.0", importer=lambda _: sdk)

    assert reporter.enabled is True
    assert sdk.inits == [
        {"dsn": "https://key@example.invalid/1", "release": "0.1.0", "traces_sample_rate": 0.0}
    ]


def test_capturing_sends_the_failure_and_flushes() -> None:
    sdk = FakeSdk()
    reporter = configure("https://key@example.invalid/1", importer=lambda _: sdk)
    failure = RuntimeError("database vanished")

    assert reporter.capture(failure) is True
    assert sdk.captured == [failure]
    assert sdk.flushes == [2.0]


def test_a_disabled_reporter_sends_nothing() -> None:
    assert DISABLED.capture(RuntimeError("boom")) is False


def test_a_missing_sdk_names_the_extra_to_install() -> None:
    def missing(name: str) -> ModuleType:
        raise ImportError(name)

    with pytest.raises(ErrorReportingUnavailableError) as caught:
        configure("https://key@example.invalid/1", importer=missing)

    assert EXTRA in caught.value.message


def test_an_unexpected_failure_is_reported_and_exits_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk()
    monkeypatch.setitem(sys.modules, "sentry_sdk", sdk)
    monkeypatch.setenv(ENV_VAR, "https://key@example.invalid/1")

    def explode(database: object) -> object:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr("bayline.cli.commands.metrics.site_metrics", explode)
    status = main(["--db", _database(tmp_path), "metrics"], out=_sink(), err=_sink())

    assert status == 2
    assert [type(error).__name__ for error in sdk.captured] == ["RuntimeError"]
    assert sdk.inits and sdk.inits[0]["dsn"] == "https://key@example.invalid/1"


def test_a_typed_refusal_is_not_sent_to_the_tracker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk = FakeSdk()
    monkeypatch.setitem(sys.modules, "sentry_sdk", sdk)
    monkeypatch.setenv(ENV_VAR, "https://key@example.invalid/1")

    status = main(
        ["--db", _database(tmp_path), "invoice", "show", "--id", "inv_missing"],
        out=_sink(),
        err=_sink(),
    )

    assert status != 0
    assert sdk.captured == []


def test_without_a_dsn_an_unexpected_failure_still_exits_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.delitem(sys.modules, "sentry_sdk", raising=False)

    def explode(database: object) -> object:
        raise RuntimeError("the disk went away")

    monkeypatch.setattr("bayline.cli.commands.metrics.site_metrics", explode)
    status = main(["--db", _database(tmp_path), "metrics"], out=_sink(), err=_sink())

    assert status == 2
    assert "sentry_sdk" not in sys.modules


def _database(tmp_path: Path) -> str:
    """Create a site database and return its path."""

    path = tmp_path / "site.db"
    assert main(["db", "init", "--path", str(path)], out=_sink(), err=_sink()) == 0
    return str(path)


def _sink() -> Any:
    return io.StringIO()


def test_the_reporter_keeps_the_sdk_it_was_built_with() -> None:
    sdk = FakeSdk()
    reporter = configure("https://key@example.invalid/1", importer=lambda _: sdk)

    assert isinstance(reporter, Reporter)
    assert reporter.sdk is sdk


def test_a_site_without_a_tracker_still_keeps_its_own_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(sys.modules, "sentry_sdk", raising=False)
    log = tmp_path / "site-errors.jsonl"
    reporter = configure(None, log_path=log)

    assert reporter.capture(RuntimeError("the disk went away")) is False

    entry = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert entry["error"] == "RuntimeError"
    assert entry["message"] == "the disk went away"
    assert "sentry_sdk" not in sys.modules


def test_a_tracker_is_added_on_top_of_the_local_log(tmp_path: Path) -> None:
    sdk = FakeSdk()
    log = tmp_path / "site-errors.jsonl"
    reporter = configure(
        "https://key@example.invalid/1",
        release="0.5.0",
        log_path=log,
        importer=lambda _: sdk,
    )

    assert reporter.capture(RuntimeError("boom")) is True

    assert [type(error).__name__ for error in sdk.captured] == ["RuntimeError"]
    assert json.loads(log.read_text(encoding="utf-8").splitlines()[0])["release"] == "0.5.0"


def test_a_full_log_is_retired_instead_of_growing_forever(tmp_path: Path) -> None:
    log = tmp_path / "site-errors.jsonl"
    log.write_text("x" * (MAX_LOG_BYTES + 1), encoding="utf-8")

    configure(None, log_path=log).capture(RuntimeError("late"))

    assert (tmp_path / "site-errors.1.jsonl").exists()
    assert len(log.read_text(encoding="utf-8").splitlines()) == 1


def test_an_unwritable_log_never_masks_the_crash(tmp_path: Path) -> None:
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory", encoding="utf-8")

    reporter = configure(None, log_path=blocker / "site-errors.jsonl")

    assert reporter.capture(RuntimeError("boom")) is False


def test_the_log_lives_beside_the_database() -> None:
    assert error_log_path(Path("/var/lib/bayline/site.db")) == Path(
        "/var/lib/bayline/site-errors.jsonl"
    )


def test_the_environment_can_name_the_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    elsewhere = tmp_path / "elsewhere.jsonl"
    monkeypatch.setenv(LOG_ENV_VAR, str(elsewhere))

    assert log_path_for("/var/lib/bayline/site.db") == elsewhere


def test_no_database_and_no_override_means_no_log(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(LOG_ENV_VAR, raising=False)

    assert log_path_for(None) is None


def test_a_missing_log_reads_as_nothing_crashed(tmp_path: Path) -> None:
    assert read_log(tmp_path / "never-written.jsonl") == []


def test_the_reader_returns_the_newest_first_and_skips_a_torn_line(tmp_path: Path) -> None:
    path = tmp_path / "site-errors.jsonl"
    good = json.dumps({"at": "2026-01-01T00:00:00+00:00", "error": "Early", "message": "a"})
    later = json.dumps({"at": "2026-01-03T00:00:00+00:00", "error": "Late", "message": "c"})
    path.write_text(f'{good}\n{{"at": "2026-01-02T0\n{later}\n', encoding="utf-8")

    assert [failure.error for failure in read_log(path)] == ["Late", "Early"]
    assert [failure.error for failure in read_log(path, limit=1)] == ["Late"]


class _CaptureOnly(ModuleType):
    """An SDK that can send but has no flush, as a later major may well be."""

    def __init__(self) -> None:
        super().__init__("sentry_sdk")
        self.captured: list[BaseException] = []

    def init(self, **options: Any) -> None:
        self.options = options

    def capture_exception(self, error: BaseException) -> None:
        self.captured.append(error)


class _Silent(ModuleType):
    """An SDK whose surface this code does not recognise at all."""

    def __init__(self) -> None:
        super().__init__("sentry_sdk")

    def init(self, **options: Any) -> None:
        self.options = options


def test_a_sdk_without_flush_still_sends(tmp_path: Path) -> None:
    sdk = _CaptureOnly()
    reporter = configure(
        "https://key@example.invalid/1",
        log_path=tmp_path / "errors.jsonl",
        importer=lambda _: sdk,
    )
    failure = RuntimeError("database vanished")

    assert reporter.capture(failure) is True
    assert sdk.captured == [failure]


def test_a_sdk_this_code_does_not_recognise_records_locally_and_says_so(
    tmp_path: Path,
) -> None:
    reporter = configure(
        "https://key@example.invalid/1",
        log_path=tmp_path / "errors.jsonl",
        importer=lambda _: _Silent(),
    )

    assert reporter.capture(RuntimeError("database vanished")) is False
    assert read_log(tmp_path / "errors.jsonl")[0].error == "RuntimeError"
