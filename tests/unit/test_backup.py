"""Backup, verification and restore behaviour."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bayline.errors import StorageError
from bayline.services.backup import backup_site, restore_site_backup
from bayline.services.facilities import create_facility
from bayline.store import repositories
from bayline.store.backup import backup_database, verify_backup
from bayline.store.db import Database
from bayline.store.migrations import apply_pending, load_migrations


@pytest.fixture()
def live(tmp_path: Path) -> Path:
    path = tmp_path / "site.db"
    with Database.open(path) as database:
        apply_pending(database)
        create_facility(
            database,
            code="NORTH",
            name="North Yard",
            timezone_name="Africa/Cairo",
            actor="amira",
            moment=datetime(2026, 3, 2, 9, 30, tzinfo=timezone.utc),
        )
    return path


def test_backup_writes_a_private_copy(live: Path, tmp_path: Path) -> None:
    target = tmp_path / "backup.db"

    written = backup_database(live, target)

    assert written == target
    assert target.exists()
    assert target.stat().st_mode & 0o777 == 0o600
    assert verify_backup(target) == tuple(range(1, len(load_migrations()) + 1))


def test_backup_refuses_to_overwrite_an_existing_file(live: Path, tmp_path: Path) -> None:
    target = tmp_path / "backup.db"
    target.write_text("")

    with pytest.raises(StorageError) as raised:
        backup_database(live, target)

    assert "refusing to overwrite" in raised.value.message


def test_backup_of_a_missing_database_is_refused(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        backup_database(tmp_path / "absent.db", tmp_path / "backup.db")


def test_verify_refuses_a_file_that_is_not_a_database(tmp_path: Path) -> None:
    broken = tmp_path / "broken.db"
    broken.write_text("not a database")

    with pytest.raises(StorageError):
        verify_backup(broken)


def test_restore_round_trips_the_data(live: Path, tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    backup_database(live, backup)
    restored = tmp_path / "restored.db"

    restore_site_backup(backup=backup, target=restored)

    with Database.open(restored) as database:
        facilities = repositories.facilities.list_all(database)

    assert [facility.code for facility in facilities] == ["NORTH"]


def test_restore_refuses_an_existing_target(live: Path, tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    backup_database(live, backup)
    target = tmp_path / "taken.db"
    target.write_text("")

    with pytest.raises(StorageError):
        restore_site_backup(backup=backup, target=target)


def test_restore_refuses_a_backup_from_another_schema(live: Path, tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    backup_database(live, backup)
    with sqlite3.connect(backup) as connection:
        connection.execute("DELETE FROM schema_migrations WHERE version = 1")
        connection.commit()

    with pytest.raises(StorageError) as raised:
        restore_site_backup(backup=backup, target=tmp_path / "restored.db")

    assert "schema" in raised.value.message


def test_backup_through_the_service_is_audited(live: Path, tmp_path: Path) -> None:
    with Database.open(live) as database:
        written = backup_site(
            database,
            source=live,
            target=tmp_path / "backup.db",
            actor="amira",
            moment=datetime(2026, 3, 2, 10, 0, tzinfo=timezone.utc),
        )
        entries = repositories.audit.list_recent(database, 1)

    assert written.exists()
    assert entries[0].action == "database.backup"
    assert entries[0].detail == {"source": str(live), "backup": str(written)}
