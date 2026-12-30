"""Backup use cases: take a copy and record that it happened."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from bayline.errors import StorageError, validation_failure
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.store import backup as store_backup
from bayline.store.db import Database


def backup_site(
    database: Database,
    *,
    source: Path,
    target: Path,
    actor: object,
    moment: datetime | None = None,
) -> Path:
    """Copy the live database and leave an audit entry naming the copy."""

    written = store_backup.backup_database(source, target)
    occurred_at = moment or utc_now()
    with database.transaction():
        record_audit(
            database,
            actor=actor,
            action="database.backup",
            entity_type="database",
            entity_id=source.name,
            detail={"source": str(source), "backup": str(written)},
            occurred_at=occurred_at,
        )
    return written


MINIMUM_MATCH = 3


def prune_backups(directory: Path, *, match: str, keep: int, dry_run: bool = False) -> list[Path]:
    """Delete the oldest backups in a directory, keeping the newest ``keep``.

    The prefix is required rather than inferred: a command that deletes files
    must be told exactly which series it owns, and it never touches a directory
    or a file whose name it was not pointed at.
    """

    if len(match) < MINIMUM_MATCH:
        raise validation_failure("match", f"at least {MINIMUM_MATCH} characters")
    if keep < 1:
        raise validation_failure("keep", "at least one backup")
    if not directory.is_dir():
        raise StorageError(f"{directory} is not a directory")
    candidates = sorted(
        (
            entry
            for entry in directory.iterdir()
            if entry.is_file() and entry.name.startswith(match)
        ),
        key=lambda entry: (entry.stat().st_mtime, entry.name),
        reverse=True,
    )
    doomed = candidates[keep:]
    if not dry_run:
        for path in doomed:
            path.unlink()
    return doomed


def verify_site_backup(path: Path) -> tuple[int, ...]:
    """Check a backup file and return the schema versions it records."""

    return store_backup.verify_backup(path)


def restore_site_backup(*, backup: Path, target: Path) -> Path:
    """Restore a verified backup into a fresh database file."""

    return store_backup.restore_database(backup, target)
