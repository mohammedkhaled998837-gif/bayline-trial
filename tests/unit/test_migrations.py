"""Migration loading, contiguity checks and atomic application."""

from __future__ import annotations

import sqlite3

import pytest

from bayline.errors import StorageError
from bayline.store.db import Database
from bayline.store.migrations import (
    Migration,
    applied_versions,
    apply_pending,
    check_contiguous,
    load_migrations,
    split_statements,
)


def test_shipped_migrations_are_contiguous_and_start_at_one() -> None:
    migrations = load_migrations()

    assert migrations
    assert [migration.version for migration in migrations] == list(range(1, len(migrations) + 1))


def test_apply_pending_builds_the_schema_and_records_versions() -> None:
    with Database.in_memory() as database:
        applied = apply_pending(database)

        assert applied == tuple(range(1, len(load_migrations()) + 1))
        tables = {
            row["name"]
            for row in database.query_all("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"facilities", "doors", "carriers", "contracts", "appointments"} <= tables
        assert applied_versions(database) == applied


def test_apply_pending_is_idempotent() -> None:
    with Database.in_memory() as database:
        apply_pending(database)

        assert apply_pending(database) == ()


def test_a_gap_in_versions_is_refused_before_anything_is_applied() -> None:
    broken = (
        Migration(version=1, name="first", statements=("CREATE TABLE a (id INTEGER)",)),
        Migration(version=3, name="third", statements=("CREATE TABLE c (id INTEGER)",)),
    )

    with pytest.raises(StorageError) as raised:
        check_contiguous(broken)

    assert "must be 1..2" in raised.value.message


def test_duplicate_names_are_refused() -> None:
    duplicated = (
        Migration(version=1, name="same", statements=("CREATE TABLE a (id INTEGER)",)),
        Migration(version=2, name="same", statements=("CREATE TABLE b (id INTEGER)",)),
    )

    with pytest.raises(StorageError):
        check_contiguous(duplicated)


def test_a_failing_migration_leaves_the_previous_version_in_place() -> None:
    plan = (
        Migration(version=1, name="good", statements=("CREATE TABLE good (id INTEGER)",)),
        Migration(
            version=2,
            name="bad",
            statements=("CREATE TABLE bad (id INTEGER)", "CREATE TABLE bad (id INTEGER)"),
        ),
    )
    with Database.in_memory() as database:
        with pytest.raises(sqlite3.OperationalError):
            apply_pending(database, plan)

        assert applied_versions(database) == (1,)
        tables = {
            row["name"]
            for row in database.query_all("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "good" in tables
        assert "bad" not in tables


def test_a_database_from_a_newer_release_is_refused() -> None:
    newer = (
        Migration(version=1, name="first", statements=("CREATE TABLE a (id INTEGER)",)),
        Migration(version=2, name="second", statements=("CREATE TABLE b (id INTEGER)",)),
    )
    with Database.in_memory() as database:
        apply_pending(database, newer)

        with pytest.raises(StorageError) as raised:
            apply_pending(database, newer[:1])

    assert "unknown migration versions" in raised.value.message


def test_split_statements_handles_semicolons_in_strings() -> None:
    script = "CREATE TABLE a (label TEXT);\nINSERT INTO a VALUES ('x;y');\n"

    assert split_statements(script) == (
        "CREATE TABLE a (label TEXT);",
        "INSERT INTO a VALUES ('x;y');",
    )


def test_split_statements_refuses_an_unterminated_script() -> None:
    with pytest.raises(StorageError):
        split_statements("CREATE TABLE a (id INTEGER)")


STAMP = "2026-03-01T00:00:00Z"
LATER = "2026-04-01T00:00:00Z"


def _seed(database: Database, *rows: tuple[str, tuple[object, ...]]) -> None:
    """Write rows the way the store does, inside a transaction, with bound values."""

    with database.transaction() as connection:
        for statement, parameters in rows:
            connection.execute(statement, parameters)


def _seed_a_site(database: Database, *, with_payment: bool = False) -> None:
    """A facility, a carrier and one issued invoice, as an older release left them."""

    rows: list[tuple[str, tuple[object, ...]]] = [
        (
            "INSERT INTO facilities (id, code, name, timezone, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("fac_1", "NORTH", "North", "UTC", STAMP, STAMP),
        ),
        (
            "INSERT INTO carriers (id, code, name, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("car_1", "ACME", "Acme", "active", STAMP, STAMP),
        ),
        (
            "INSERT INTO invoices (id, facility_id, carrier_id, number, period_start, "
            "period_end, status, subtotal_cents, tax_cents, total_cents, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "inv_1",
                "fac_1",
                "car_1",
                "NORTH-2026-00001",
                STAMP,
                LATER,
                "issued",
                5000,
                0,
                5000,
                STAMP,
                STAMP,
            ),
        ),
    ]
    if with_payment:
        rows.append(
            (
                "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
                "reference, received_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("pay_1", "fac_1", "inv_1", "car_1", 2500, "TRX-1", STAMP, STAMP),
            )
        )
    _seed(database, *rows)


def test_an_older_database_is_upgraded_and_its_data_survives() -> None:
    """The real upgrade path: a site that has been running for a while, then updates."""

    migrations = load_migrations()
    with Database.in_memory() as database:
        apply_pending(database, migrations[:-1])
        _seed_a_site(database)

        applied = apply_pending(database)

        assert applied == (migrations[-1].version,)
        assert database.query_one("SELECT code FROM facilities")["code"] == "NORTH"


def test_the_allocation_migration_gives_old_receipts_their_invoice() -> None:
    """Every receipt written before allocations existed paid its own invoice in full."""

    migrations = load_migrations()
    allocation = next(m for m in migrations if m.name.endswith("allocations"))
    older = tuple(migration for migration in migrations if migration.version < allocation.version)
    with Database.in_memory() as database:
        apply_pending(database, older)
        _seed_a_site(database, with_payment=True)

        apply_pending(database)

        rows = database.query_all(
            "SELECT invoice_id, amount_cents FROM payment_allocations WHERE payment_id = 'pay_1'"
        )
        assert [(row["invoice_id"], row["amount_cents"]) for row in rows] == [("inv_1", 2500)]
