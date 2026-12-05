"""Regression coverage for databases that already have education tables before ledger adoption."""

import importlib.util
import sqlite3
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "a1os_existing_education_migration_runner",
    API_ROOT / "api" / "migrations.py",
)
assert SPEC is not None and SPEC.loader is not None
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


def test_existing_education_rows_survive_migration_ledger_adoption(tmp_path):
    database = tmp_path / "canonical-staging-copy.db"
    connection = sqlite3.connect(database)
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        connection.executescript(
            (API_ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
        )
        organization_id = connection.execute(
            "INSERT INTO organizations (code, name, industry) VALUES ('EDU', 'Education', 'education')"
        ).lastrowid
        # Recreate the legacy table shape; the canonical schema already creates it.
        connection.execute("DROP TABLE education_students")
        connection.execute(
            """
            CREATE TABLE education_students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL REFERENCES organizations(id),
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO education_students (organization_id, first_name, last_name) VALUES (?, 'Existing', 'Student')",
            (organization_id,),
        )
        connection.commit()

        RUNNER.apply_migrations(
            connection,
            API_ROOT / "database" / "schema.sql",
            API_ROOT / "api" / "migrations",
        )

        student = connection.execute(
            "SELECT organization_id, first_name, last_name FROM education_students"
        ).fetchone()
        assert student == (organization_id, "Existing", "Student")
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        connection.close()
