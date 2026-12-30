"""Health checks a supervisor can run against a live site database."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from bayline.errors import StorageError
from bayline.services.integrity import check_money
from bayline.store.db import Database
from bayline.store.migrations import applied_versions, load_migrations


@dataclass(frozen=True, slots=True)
class HealthCheck:
    """One check and what it found."""

    name: str
    healthy: bool
    detail: str


@dataclass(frozen=True, slots=True)
class Advisory:
    """A finding worth knowing that does not stop the site working."""

    name: str
    detail: str


@dataclass(frozen=True, slots=True)
class HealthReport:
    """The full answer to 'is this site usable right now'."""

    checks: tuple[HealthCheck, ...]
    advisories: tuple[Advisory, ...] = ()

    @property
    def healthy(self) -> bool:
        """Report whether every check passed."""

        return all(check.healthy for check in self.checks)

    def to_payload(self) -> dict[str, object]:
        """The report as the JSON a monitor reads."""

        return {
            "healthy": self.healthy,
            "checks": [
                {"name": check.name, "healthy": check.healthy, "detail": check.detail}
                for check in self.checks
            ],
            "advisories": [
                {"name": advisory.name, "detail": advisory.detail} for advisory in self.advisories
            ],
        }


class _ProbeRollbackError(Exception):
    """Internal signal used to roll the probe transaction back."""


def check_site(
    database: Database, *, path: Path, moment: datetime, books: bool = False
) -> HealthReport:
    """Run the schema, integrity and write checks in that order.

    ``books`` adds the money check as an advisory. It is off by default because the
    check reads every invoice, and a supervisor probing every minute should not pay
    for that; a money problem is also not a reason to call a working site unusable,
    so it never changes the verdict, only what the report says.
    """

    checks = [
        _schema_check(database),
        _integrity_check(database),
        _write_check(database, moment),
    ]
    del path
    advisories = (_books_advisory(database),) if books else ()
    return HealthReport(checks=tuple(checks), advisories=advisories)


def _books_advisory(database: Database) -> Advisory:
    """What `money check` says about this site, as one line."""

    problems = check_money(database)
    if not problems:
        return Advisory(name="books", detail="no money problems")
    codes = ", ".join(sorted({problem.code for problem in problems}))
    return Advisory(name="books", detail=f"{len(problems)} problem(s): {codes}")


def _schema_check(database: Database) -> HealthCheck:
    try:
        applied = applied_versions(database)
    except sqlite3.Error as error:
        return HealthCheck(name="schema", healthy=False, detail=f"unreadable: {error}")
    expected = tuple(migration.version for migration in load_migrations())
    healthy = applied == expected
    if healthy:
        detail = f"schema {applied[-1] if applied else 0} of {expected[-1] if expected else 0}"
    else:
        detail = f"schema {applied} does not match the build's {expected}"
    return HealthCheck(name="schema", healthy=healthy, detail=detail)


def _integrity_check(database: Database) -> HealthCheck:
    try:
        row = database.query_one("PRAGMA integrity_check")
    except sqlite3.Error as error:
        return HealthCheck(name="integrity", healthy=False, detail=f"unreadable: {error}")
    result = "" if row is None else str(row[0])
    return HealthCheck(name="integrity", healthy=result == "ok", detail=result or "no answer")


def _write_check(database: Database, moment: datetime) -> HealthCheck:
    """Prove the database accepts a write by opening and rolling back a scope."""

    try:
        with database.transaction():
            database.execute(
                "INSERT INTO audit_log (occurred_at, actor, action, entity_type, entity_id, "
                "detail) VALUES (?, 'health', 'health.probe', 'database', 'probe', '{}')",
                (moment.isoformat(),),
            )
            raise _ProbeRollbackError
    except _ProbeRollbackError:
        return HealthCheck(
            name="writable", healthy=True, detail="write scope opened and rolled back"
        )
    except StorageError as error:
        return HealthCheck(name="writable", healthy=False, detail=error.message)
    except sqlite3.Error as error:
        return HealthCheck(name="writable", healthy=False, detail=f"write refused: {error}")
