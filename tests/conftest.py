"""Shared fixtures: a migrated in-memory database and a fixed clock."""

from __future__ import annotations

import io
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bayline.cli.app import main
from bayline.store.db import Database
from bayline.store.migrations import apply_pending

MOMENT = datetime(2026, 3, 2, 9, 30, 0, tzinfo=timezone.utc)


@pytest.fixture()
def database() -> Iterator[Database]:
    with Database.in_memory() as database:
        apply_pending(database)
        yield database


@pytest.fixture()
def moment() -> datetime:
    return MOMENT


@pytest.fixture()
def site(tmp_path: Path) -> Path:
    """A fresh on-disk site database, created through the real CLI."""

    path = tmp_path / "site.db"
    status = main(["db", "init", "--path", str(path)], out=io.StringIO(), err=io.StringIO())
    assert status == 0
    return path
