"""Tests for the canonical platform SQLite migration runner."""

import importlib.util
import sqlite3
from pathlib import Path

import pytest

API_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_PATH = API_ROOT / "api" / "migrations.py"
SPEC = importlib.util.spec_from_file_location("a1os_test_migrations", MIGRATIONS_PATH)
assert SPEC is not None and SPEC.loader is not None
MIGRATIONS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATIONS)
apply_migrations = MIGRATIONS.apply_migrations


def _paths(tmp_path, *, baseline="CREATE TABLE baseline (id INTEGER PRIMARY KEY);"):
    schema = tmp_path / "schema.sql"
    schema.write_text(baseline, encoding="utf-8")
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    database = tmp_path / "test.db"
    connection = sqlite3.connect(database, isolation_level=None)
    return schema, migrations, connection


def test_migrations_apply_once_and_are_repeatable(tmp_path):
    schema, migrations, connection = _paths(tmp_path)
    (migrations / "0001_platform_foundation.sql").write_text(
        "CREATE TABLE platform_resources (id INTEGER PRIMARY KEY, name TEXT NOT NULL);",
        encoding="utf-8",
    )

    try:
        first = apply_migrations(connection, schema, migrations)
        second = apply_migrations(connection, schema, migrations)

        assert first == ["0000_canonical_schema", "0001_platform_foundation"]
        assert second == []
        assert connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall() == [
            ("0000_canonical_schema",),
            ("0001_platform_foundation",),
        ]
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        ).fetchall() == [
            ("baseline",),
            ("platform_resources",),
            ("schema_migrations",),
        ]
    finally:
        connection.close()


def test_applied_migration_checksum_cannot_be_rewritten(tmp_path):
    schema, migrations, connection = _paths(tmp_path)
    migration = migrations / "0001_example.sql"
    migration.write_text("CREATE TABLE example (id INTEGER);", encoding="utf-8")

    try:
        apply_migrations(connection, schema, migrations)
        migration.write_text("CREATE TABLE example (id INTEGER, label TEXT);", encoding="utf-8")

        with pytest.raises(RuntimeError, match="checksum mismatch"):
            apply_migrations(connection, schema, migrations)
    finally:
        connection.close()


def test_failed_migration_rolls_back_ddl_and_ledger_entry(tmp_path):
    schema, migrations, connection = _paths(tmp_path)
    migration = migrations / "0001_failing.sql"
    migration.write_text(
        "CREATE TABLE should_rollback (id INTEGER);\n"
        "INSERT INTO table_that_does_not_exist VALUES (1);",
        encoding="utf-8",
    )

    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(connection, schema, migrations)

        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'should_rollback'"
        ).fetchone()
        recorded = connection.execute(
            "SELECT 1 FROM schema_migrations WHERE version = '0001_failing'"
        ).fetchone()
        assert table is None
        assert recorded is None
        assert connection.execute(
            "SELECT 1 FROM schema_migrations WHERE version = '0000_canonical_schema'"
        ).fetchone() is not None
    finally:
        connection.close()


def test_baseline_schema_is_immutable_after_first_application(tmp_path):
    schema, migrations, connection = _paths(tmp_path)
    try:
        apply_migrations(connection, schema, migrations)
        schema.write_text(
            "CREATE TABLE baseline (id INTEGER PRIMARY KEY, changed TEXT);",
            encoding="utf-8",
        )

        with pytest.raises(RuntimeError, match="checksum mismatch"):
            apply_migrations(connection, schema, migrations)
    finally:
        connection.close()


def test_migration_filename_order_is_validated(tmp_path):
    schema, migrations, connection = _paths(tmp_path)
    (migrations / "platform.sql").write_text(
        "CREATE TABLE platform (id INTEGER);", encoding="utf-8"
    )

    try:
        with pytest.raises(ValueError, match="Invalid migration filename"):
            apply_migrations(connection, schema, migrations)
    finally:
        connection.close()
