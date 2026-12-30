"""Connection ownership, file permissions and transaction scopes."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from bayline.errors import StorageError
from bayline.store.db import Database


def test_open_creates_a_private_database_file(tmp_path: Path) -> None:
    path = tmp_path / "site.db"

    with Database.open(path) as database:
        assert database.query_one("SELECT 1 AS answer")["answer"] == 1

    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600


def test_open_tightens_a_world_readable_database(tmp_path: Path) -> None:
    """A file that inherited the directory's permissions is put right, not refused.

    A database the program made itself must not be a dead end: the mode is asked for again,
    which is what actually decides it on a directory that inherits an access control list.
    """

    path = tmp_path / "loose.db"
    path.write_text("")
    path.chmod(0o644)

    with Database.open(path):
        pass

    assert path.stat().st_mode & 0o777 == 0o600


def test_open_refuses_a_database_it_cannot_tighten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the file system will not give the bits back, the refusal stands."""

    path = tmp_path / "stuck.db"
    path.write_text("")
    path.chmod(0o644)

    def refuse(self: Path, mode: int) -> None:
        raise OSError("the file system said no")

    monkeypatch.setattr(Path, "chmod", refuse)

    with pytest.raises(StorageError) as raised:
        Database.open(path)

    assert "owner-only permissions" in raised.value.message


def test_open_accepts_the_same_file_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows reports the mode bits from the read-only flag, so every file there looks loose.

    The check is a POSIX one and Windows keeps its own permissions, so it is skipped there
    rather than refusing every database the program opens.
    """

    path = tmp_path / "windows.db"
    path.write_text("")
    path.chmod(0o644)
    monkeypatch.setattr(os, "name", "nt")

    with Database.open(path) as database:
        assert database is not None


def test_write_outside_a_transaction_is_refused() -> None:
    with Database.in_memory() as database, pytest.raises(StorageError) as raised:
        database.execute("CREATE TABLE probe (id INTEGER)")

    assert raised.value.message == "write attempted outside a transaction scope"


def test_transaction_commits_on_success() -> None:
    with Database.in_memory() as database:
        with database.transaction() as connection:
            connection.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY)")
            connection.execute("INSERT INTO probe (id) VALUES (1)")

        assert database.query_all("SELECT id FROM probe")[0]["id"] == 1


def test_transaction_rolls_back_the_whole_scope_on_failure() -> None:
    with Database.in_memory() as database:
        with database.transaction() as connection:
            connection.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY)")

        with pytest.raises(RuntimeError), database.transaction() as connection:
            connection.execute("INSERT INTO probe (id) VALUES (1)")
            connection.execute("INSERT INTO probe (id) VALUES (2)")
            raise RuntimeError("caller changed its mind")

        assert database.query_all("SELECT id FROM probe") == []


def test_nested_scope_joins_the_outer_transaction() -> None:
    with Database.in_memory() as database:
        with database.transaction() as connection:
            connection.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY)")
            with database.transaction() as inner:
                assert inner is connection
                inner.execute("INSERT INTO probe (id) VALUES (7)")
            assert database.in_transaction

        assert database.query_all("SELECT id FROM probe")[0]["id"] == 7


def test_failed_inner_scope_rolls_back_only_its_own_rows() -> None:
    with Database.in_memory() as database:
        with database.transaction() as connection:
            connection.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY)")
            connection.execute("INSERT INTO probe (id) VALUES (1)")
            with pytest.raises(ValueError), database.transaction() as inner:
                inner.execute("INSERT INTO probe (id) VALUES (2)")
                raise ValueError("inner failed")
            connection.execute("INSERT INTO probe (id) VALUES (3)")

        assert [row["id"] for row in database.query_all("SELECT id FROM probe")] == [1, 3]


def test_foreign_keys_are_enforced() -> None:
    import sqlite3

    with Database.in_memory() as database:
        with database.transaction() as connection:
            connection.execute("CREATE TABLE parent (id TEXT PRIMARY KEY)")
            connection.execute(
                "CREATE TABLE child (id TEXT PRIMARY KEY, parent_id TEXT NOT NULL "
                "REFERENCES parent (id))"
            )

        with pytest.raises(sqlite3.IntegrityError), database.transaction() as connection:
            connection.execute("INSERT INTO child (id, parent_id) VALUES ('c', 'missing')")
