"""Deterministic, checksummed SQLite schema migrations for the A1OS platform API."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path
from typing import Iterator

_MIGRATION_FILE = re.compile(r"^(?P<order>\d{4,})_[a-z0-9][a-z0-9_]*\.sql$")
_TRANSACTION_WORDS = {"BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE"}


def _statements(script: str, source: str) -> Iterator[str]:
    """Split SQL with SQLite's own completeness parser (supports triggers)."""
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            statement = pending.strip()
            if statement:
                yield statement
            pending = ""

    if pending.strip():
        candidate = pending + "\n;"
        if not sqlite3.complete_statement(candidate):
            raise ValueError(f"Incomplete SQL statement in {source}")
        yield candidate.strip()


def _execute_script(connection: sqlite3.Connection, script: str, source: str) -> None:
    statements = list(_statements(script, source))
    if not statements:
        raise ValueError(f"Migration is empty: {source}")

    for statement in statements:
        first_word = re.match(r"\s*([A-Za-z]+)", statement)
        if first_word and first_word.group(1).upper() in _TRANSACTION_WORDS:
            raise ValueError(
                f"Transaction control is managed by the migration runner: {source}"
            )
        connection.execute(statement)


def _apply_one(
    connection: sqlite3.Connection,
    version: str,
    script: str,
    source: str,
) -> bool:
    checksum = hashlib.sha256(script.encode("utf-8")).hexdigest()
    connection.execute("BEGIN IMMEDIATE")
    try:
        applied = connection.execute(
            "SELECT checksum FROM schema_migrations WHERE version = ?",
            (version,),
        ).fetchone()

        if applied:
            if applied[0] != checksum:
                raise RuntimeError(
                    f"Applied migration checksum mismatch for {version}; "
                    "create a new forward migration instead of editing history"
                )
            connection.commit()
            return False

        _execute_script(connection, script, source)
        connection.execute(
            """
            INSERT INTO schema_migrations (version, checksum)
            VALUES (?, ?)
            """,
            (version, checksum),
        )
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise


def apply_migrations(
    connection: sqlite3.Connection,
    schema_path: Path,
    migrations_dir: Path,
) -> list[str]:
    """Apply the canonical baseline once, then ordered SQL migrations.

    The baseline schema is immutable after its first successful application.
    Subsequent schema changes belong in numbered files under migrations_dir.
    Each migration and its ledger record commit atomically.
    """
    schema_path = Path(schema_path)
    migrations_dir = Path(migrations_dir)

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            checksum TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(schema_migrations)")
    }
    if not {"version", "checksum", "applied_at"}.issubset(columns):
        raise RuntimeError("schema_migrations has an incompatible table definition")

    applied_now: list[str] = []
    baseline = schema_path.read_text(encoding="utf-8")
    if _apply_one(connection, "0000_canonical_schema", baseline, str(schema_path)):
        applied_now.append("0000_canonical_schema")

    if not migrations_dir.exists():
        return applied_now
    if not migrations_dir.is_dir():
        raise RuntimeError(f"Migration path is not a directory: {migrations_dir}")

    files = sorted(migrations_dir.glob("*.sql"), key=lambda path: path.name)
    seen_orders: set[str] = set()
    for path in files:
        match = _MIGRATION_FILE.fullmatch(path.name)
        if not match:
            raise ValueError(
                f"Invalid migration filename {path.name}; expected NNNN_description.sql"
            )
        order = match.group("order")
        if order in seen_orders:
            raise ValueError(f"Duplicate migration order: {order}")
        seen_orders.add(order)

        script = path.read_text(encoding="utf-8")
        if _apply_one(connection, path.stem, script, str(path)):
            applied_now.append(path.stem)

    return applied_now
