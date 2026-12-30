"""Error reporting: a local crash log that always works, and an optional tracker.

A site that runs Bayline unattended wants to hear about the crashes nobody was
watching. Two things do that, and they are independent:

* The site keeps its own log. Every unexpected failure is appended to a JSON
  lines file beside the database, so the answer to "did anything crash last
  night" is a command on the machine itself, with no account and no network.
* If ``BAYLINE_SENTRY_DSN`` is set, the same failure is also sent to a
  Sentry-compatible project. With the variable unset nothing is imported and
  nothing leaves the machine.

Only unexpected failures are recorded. A refused booking or a bad argument is
the product working, and filling the log with them would bury the crashes that
matter.
"""

from __future__ import annotations

import importlib
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from bayline.errors import BaylineError
from bayline.services.clock import utc_now

ENV_VAR = "BAYLINE_SENTRY_DSN"
LOG_ENV_VAR = "BAYLINE_ERROR_LOG"
EXTRA = "bayline[observability]"
FLUSH_TIMEOUT_SECONDS = 2.0
MAX_LOG_BYTES = 1_048_576
DEFAULT_LIMIT = 20


class ErrorReportingUnavailableError(BaylineError):
    """The DSN is configured but the SDK that would use it is not installed."""

    code = "E_ERROR_REPORTING"


@dataclass(frozen=True, slots=True)
class Reporter:
    """A handle that records unexpected failures, and optionally sends them on."""

    enabled: bool
    sdk: ModuleType | None = None
    log_path: Path | None = None
    release: str | None = None

    def record(self, error: BaseException) -> bool:
        """Append one failure to the site's own log, and say whether it landed."""

        if self.log_path is None:
            return False
        entry = {
            "at": utc_now().isoformat(),
            "error": type(error).__name__,
            "message": str(error),
            "release": self.release,
        }
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._keep_one_previous_file()
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, sort_keys=True) + "\n")
        except OSError:
            return False
        return True

    def _keep_one_previous_file(self) -> None:
        """Retire a log that has grown past its cap, so a crash loop cannot fill a disk."""

        path = self.log_path
        if path is None or not path.exists() or path.stat().st_size < MAX_LOG_BYTES:
            return
        path.replace(path.with_name(f"{path.stem}.1.jsonl"))

    def capture(self, error: BaseException) -> bool:
        """Record one failure, send it if a tracker is configured, and say if it was sent."""

        self.record(error)
        if not self.enabled or self.sdk is None:
            return False
        capture = getattr(self.sdk, "capture_exception", None)
        if capture is None:
            return False
        capture(error)
        flush = getattr(self.sdk, "flush", None)
        if flush is not None:
            flush(timeout=FLUSH_TIMEOUT_SECONDS)
        return True


DISABLED = Reporter(enabled=False)


def configure(
    dsn: str | None,
    *,
    release: str | None = None,
    log_path: Path | None = None,
    importer: Callable[[str], Any] = importlib.import_module,
) -> Reporter:
    """Build a reporter from a DSN, importing the SDK only when one is set."""

    if not dsn:
        if log_path is None and release is None:
            return DISABLED
        return Reporter(enabled=False, log_path=log_path, release=release)
    try:
        sdk = importer("sentry_sdk")
    except ImportError as exc:
        raise ErrorReportingUnavailableError(
            f"{ENV_VAR} is set but sentry-sdk is not installed; install '{EXTRA}'",
        ) from exc
    sdk.init(dsn=dsn, release=release, traces_sample_rate=0.0)
    return Reporter(enabled=True, sdk=sdk, log_path=log_path, release=release)


def error_log_path(database_path: Path) -> Path:
    """Where a site's crash log lives: beside the database it belongs to."""

    return database_path.with_name(f"{database_path.stem}-errors.jsonl")


def log_path_for(database: str | Path | None) -> Path | None:
    """The crash log for a site: ``$BAYLINE_ERROR_LOG``, else beside its database."""

    override = os.environ.get(LOG_ENV_VAR)
    if override:
        return Path(override).expanduser()
    if database is None:
        return None
    return error_log_path(Path(database))


@dataclass(frozen=True, slots=True)
class LoggedFailure:
    """One unexpected failure as the site recorded it."""

    at: str
    error: str
    message: str
    release: str | None

    def to_payload(self) -> dict[str, object]:
        """The failure as JSON, the shape the file itself uses."""

        return {
            "at": self.at,
            "error": self.error,
            "message": self.message,
            "release": self.release,
        }


def read_log(path: Path, *, limit: int = DEFAULT_LIMIT) -> list[LoggedFailure]:
    """The newest recorded failures, newest first; a missing file means nothing crashed."""

    if not path.exists():
        return []
    failures: list[LoggedFailure] = []
    for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
        entry = _parse(line)
        if entry is not None:
            failures.append(entry)
    return list(reversed(failures))


def _parse(line: str) -> LoggedFailure | None:
    """One line of the log, or nothing when a half-written line is all there is."""

    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict):
        return None
    return LoggedFailure(
        at=str(record.get("at", "")),
        error=str(record.get("error", "")),
        message=str(record.get("message", "")),
        release=record.get("release") if isinstance(record.get("release"), str) else None,
    )
