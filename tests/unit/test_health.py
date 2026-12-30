"""Health checks report schema, integrity and writability."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from bayline.services.health import check_site
from bayline.store import repositories
from bayline.store.db import Database
from bayline.store.migrations import apply_pending

MOMENT = datetime(2026, 3, 2, tzinfo=timezone.utc)


def test_a_fresh_database_is_healthy() -> None:
    with Database.in_memory() as database:
        apply_pending(database)
        report = check_site(database, path=Path(":memory:"), moment=MOMENT)
        probes = repositories.audit.list_recent(database, 5)

    assert report.healthy
    assert [check.name for check in report.checks] == ["schema", "integrity", "writable"]
    assert probes == []


def test_a_database_with_a_pending_migration_is_unhealthy() -> None:
    with Database.in_memory() as database:
        report = check_site(database, path=Path(":memory:"), moment=MOMENT)

    assert not report.healthy
    assert report.checks[0].name == "schema"
    assert not report.checks[0].healthy


def test_the_payload_names_every_check() -> None:
    with Database.in_memory() as database:
        apply_pending(database)
        payload = check_site(database, path=Path(":memory:"), moment=MOMENT).to_payload()

    assert payload["healthy"] is True
    assert [entry["name"] for entry in payload["checks"]] == [
        "schema",
        "integrity",
        "writable",
    ]
