"""SQLite connection ownership and transaction scopes.

One :class:`Database` wraps one connection. Every write goes through
:meth:`Database.execute` inside a :meth:`Database.transaction` scope, which
begins with ``BEGIN IMMEDIATE`` so check-then-write rules are decided while the
write lock is already held. A nested scope joins the outer transaction behind a
savepoint: its failure undoes only its own work, which lets a batch import keep
the rows it already accepted while the caller decides what to do with the rest.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import Final, cast

from bayline.errors import StorageError

BUSY_TIMEOUT_MS: Final[int] = 5000
MEMORY_PATH: Final[str] = ":memory:"
PRIVATE_MODE: Final[int] = 0o600


def _create_private_file(path: Path) -> None:
    """Create the database file with owner-only permissions before SQLite opens it.

    ``os.open`` asks for the mode, but a directory that inherits an access control list hands
    the new file the directory's bits instead, and the program then refuses the database it
    just made. The mode is set again after the file exists, which is what actually decides it.
    """

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, PRIVATE_MODE)
    os.close(descriptor)
    _tighten(path)


def _tighten(path: Path) -> None:
    """Ask the file system for owner-only permissions, where it keeps them."""

    if os.name == "nt":
        return
    try:
        path.chmod(PRIVATE_MODE)
    except OSError:
        return


def _assert_private(path: Path) -> None:
    """Refuse a database file other users on this machine can read.

    The check is a POSIX one: it reads the owner/group/other bits of the file mode, and on
    Windows ``st_mode`` reports those bits from the read-only flag rather than from an access
    control list, so every file there looks group-readable. Windows keeps its own permissions,
    so the check is skipped rather than refusing every database the program opens.
    """

    if os.name == "nt":
        return
    mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        # A file that inherited the directory's permissions can be put right rather than
        # refused: a database the program made itself should not be a dead end.
        _tighten(path)
        mode = path.stat().st_mode & 0o777
    if mode & 0o077:
        raise StorageError(
            f"database {path} is readable by other users (mode {mode:o}); "
            "expected owner-only permissions",
        )


class Database:
    """A connection plus the transaction boundaries built on it."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._depth = 0

    @classmethod
    def open(cls, path: Path) -> Database:
        """Open (creating when absent) a database file kept at mode 0600."""

        if path.is_dir():
            raise StorageError(f"database path {path} is a directory, not a database file")
        if path.exists():
            _assert_private(path)
        else:
            _create_private_file(path)
        try:
            connection = sqlite3.connect(path, isolation_level=None, timeout=BUSY_TIMEOUT_MS / 1000)
            _configure(connection)
        except sqlite3.DatabaseError as error:
            raise StorageError(f"database {path} cannot be opened: {error}") from error
        return cls(connection)

    @classmethod
    def in_memory(cls) -> Database:
        """Open a throwaway database, used by tests and dry runs."""

        connection = sqlite3.connect(MEMORY_PATH, isolation_level=None)
        return cls(_configure(connection))

    def close(self) -> None:
        """Close the connection; the database is unusable afterwards."""

        self._connection.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def in_transaction(self) -> bool:
        """Report whether a transaction is currently open."""

        return self._depth > 0

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block in one write transaction, joining an outer scope when present."""

        outermost = self._depth == 0
        savepoint = f"bayline_scope_{self._depth + 1}"
        if outermost:
            self._connection.execute("BEGIN IMMEDIATE")
        else:
            self._connection.execute(f"SAVEPOINT {savepoint}")
        self._depth += 1
        try:
            yield self._connection
        except BaseException:
            self._depth -= 1
            self._roll_back(outermost=outermost, savepoint=savepoint)
            raise
        self._depth -= 1
        if outermost:
            self._connection.execute("COMMIT")
        else:
            self._connection.execute(f"RELEASE SAVEPOINT {savepoint}")

    def _roll_back(self, *, outermost: bool, savepoint: str) -> None:
        """Undo this scope, rolling the whole transaction back when it is the outer one."""

        if outermost:
            self._connection.execute("ROLLBACK")
            return
        self._connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
        self._connection.execute(f"RELEASE SAVEPOINT {savepoint}")

    def execute(self, sql: str, parameters: Sequence[object] = ()) -> sqlite3.Cursor:
        """Run one write statement; refuses to run outside a transaction scope."""

        if not self.in_transaction:
            raise StorageError("write attempted outside a transaction scope")
        return self._connection.execute(sql, tuple(parameters))

    def query_all(self, sql: str, parameters: Sequence[object] = ()) -> list[sqlite3.Row]:
        """Run a read statement and return every row."""

        rows = _guarded(self._connection, sql, parameters).fetchall()
        return cast("list[sqlite3.Row]", rows)

    def query_one(self, sql: str, parameters: Sequence[object] = ()) -> sqlite3.Row | None:
        """Run a read statement and return the first row, if any."""

        row = _guarded(self._connection, sql, parameters).fetchone()
        return cast("sqlite3.Row | None", row)


def _guarded(
    connection: sqlite3.Connection, sql: str, parameters: Sequence[object]
) -> sqlite3.Cursor:
    """Run a read, turning a database with no tables into the step that fixes it.

    A file that exists and was never migrated is the first thing a new operator meets when
    they point the tool at the wrong path: "no such table: facilities" is a traceback about
    the program, and the answer is a command they can type.
    """

    try:
        return connection.execute(sql, tuple(parameters))
    except sqlite3.OperationalError as error:
        if "no such table" not in str(error):
            raise
        raise StorageError(
            "this database has no tables yet; run: bayline db init --path <file>",
        ) from error


def _configure(connection: sqlite3.Connection) -> sqlite3.Connection:
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection
