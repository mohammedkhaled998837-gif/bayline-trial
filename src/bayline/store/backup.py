"""Backup and restore of the site database.

A backup is taken with SQLite's own online backup API, so it is consistent even
while the operator keeps working. Restoring is deliberately blunt: the target
must not exist, the source must pass an integrity check, and its schema version
must match what this build understands. A half-restored database is worse than
no database.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from bayline.errors import StorageError
from bayline.store.migrations import load_migrations

PRIVATE_MODE = 0o600


def backup_database(source: Path, target: Path) -> Path:
    """Write a consistent copy of ``source`` to ``target``."""

    if not source.exists():
        raise StorageError(f"database {source} does not exist")
    if target.exists():
        raise StorageError(f"backup target {target} already exists; refusing to overwrite it")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, PRIVATE_MODE)
    os.close(descriptor)
    try:
        with sqlite3.connect(source) as origin, sqlite3.connect(target) as destination:
            origin.backup(destination)
    except sqlite3.Error as error:
        raise StorageError(f"backup failed: {error}") from error
    return target


def verify_backup(path: Path) -> tuple[int, ...]:
    """Run an integrity check and return the schema versions the file records."""

    if not path.exists():
        raise StorageError(f"backup {path} does not exist")
    try:
        with sqlite3.connect(path) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()
            if result is None or result[0] != "ok":
                raise StorageError(f"backup {path} failed its integrity check")
            rows = connection.execute("SELECT version FROM schema_migrations ORDER BY version")
            return tuple(int(row[0]) for row in rows.fetchall())
    except sqlite3.DatabaseError as error:
        raise StorageError(f"backup {path} is not a readable database: {error}") from error


def restore_database(backup: Path, target: Path) -> Path:
    """Copy a verified backup into a new database file."""

    versions = verify_backup(backup)
    expected = tuple(migration.version for migration in load_migrations())
    if versions != expected:
        raise StorageError(
            f"backup {backup} records schema {versions} but this build expects {expected}",
        )
    if target.exists():
        raise StorageError(f"restore target {target} already exists; refusing to overwrite it")
    return backup_database(backup, target)


def schema_versions_of(path: Path) -> tuple[int, ...]:
    """Schema versions recorded in a database file, for the status command."""

    with sqlite3.connect(path) as connection:
        database_rows = connection.execute("SELECT version FROM schema_migrations ORDER BY version")
        return tuple(int(row[0]) for row in database_rows.fetchall())
