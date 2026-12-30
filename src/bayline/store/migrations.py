"""Append-only schema migrations.

Migrations are numbered SQL files shipped inside the package. The runner
refuses a set with a gap or a duplicate version, applies each pending migration
in its own transaction and records the version in the same transaction, so a
failure leaves the schema exactly at the last applied version.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from importlib import resources
from typing import Final

from bayline.errors import StorageError
from bayline.store.db import Database

MIGRATION_PACKAGE: Final[str] = "bayline.store.sql"
BOOKKEEPING_TABLE: Final[str] = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)
"""


@dataclass(frozen=True, slots=True)
class Migration:
    """One numbered schema change."""

    version: int
    name: str
    statements: tuple[str, ...]


def split_statements(script: str) -> tuple[str, ...]:
    """Split a SQL script into complete statements, ignoring comment-only text."""

    statements: list[str] = []
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement:
                statements.append(statement)
            buffer = ""
    if buffer.strip():
        raise StorageError("migration script ends with an incomplete statement")
    return tuple(statements)


def load_migrations() -> tuple[Migration, ...]:
    """Read every migration script shipped with the package, oldest first."""

    directory = resources.files(MIGRATION_PACKAGE)
    migrations: list[Migration] = []
    scripts = sorted(
        (item for item in directory.iterdir() if item.name.endswith(".sql")),
        key=lambda item: item.name,
    )
    for entry in scripts:
        stem = entry.name.removesuffix(".sql")
        version_text, _, name = stem.partition("_")
        try:
            version = int(version_text)
        except ValueError as exc:
            raise StorageError(f"migration file {entry.name} has no numeric version") from exc
        migrations.append(
            Migration(
                version=version,
                name=name,
                statements=split_statements(entry.read_text(encoding="utf-8")),
            )
        )
    return tuple(migrations)


def check_contiguous(migrations: tuple[Migration, ...]) -> None:
    """Refuse a migration set whose versions do not run 1..n without a gap."""

    versions = [migration.version for migration in migrations]
    expected = list(range(1, len(migrations) + 1))
    if versions != expected:
        raise StorageError(
            f"migration versions must be 1..{len(migrations)} in order, got {versions}"
        )
    names = [migration.name for migration in migrations]
    if len(set(names)) != len(names):
        raise StorageError("migration names must be unique")


def applied_versions(database: Database) -> tuple[int, ...]:
    """Return the versions already recorded as applied, oldest first.

    A database that has never been migrated has no bookkeeping table, and that is not an
    error: nothing has been applied yet, which is the answer the health check needs in order to
    say the schema is behind.
    """

    try:
        rows = database.query_all("SELECT version FROM schema_migrations ORDER BY version")
    except StorageError:
        return ()
    return tuple(int(row["version"]) for row in rows)


def apply_pending(
    database: Database, migrations: tuple[Migration, ...] | None = None
) -> tuple[int, ...]:
    """Apply every migration newer than the recorded head and return their versions."""

    plan = migrations if migrations is not None else load_migrations()
    check_contiguous(plan)
    with database.transaction() as connection:
        connection.execute(BOOKKEEPING_TABLE)
    done = set(applied_versions(database))
    unknown = sorted(version for version in done if version > len(plan))
    if unknown:
        raise StorageError(f"database records unknown migration versions {unknown}")
    applied: list[int] = []
    for migration in plan:
        if migration.version in done:
            continue
        with database.transaction() as connection:
            for statement in migration.statements:
                connection.execute(statement)
            connection.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
                (migration.version, migration.name),
            )
        applied.append(migration.version)
    return tuple(applied)
