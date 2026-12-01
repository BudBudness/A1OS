"""Exercise the real canonical baseline plus education migration on a fresh DB."""

import importlib.util
import sqlite3
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "a1os_education_migration_test_runner",
    API_ROOT / "api" / "migrations.py",
)
assert SPEC is not None and SPEC.loader is not None
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


def test_education_foundation_migration_creates_expected_schema():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        applied = RUNNER.apply_migrations(
            connection,
            API_ROOT / "database" / "schema.sql",
            API_ROOT / "api" / "migrations",
        )
        expected_tables = {
            "education_students",
            "education_parents",
            "education_admissions",
            "education_attendance",
            "education_fees",
            "education_site_content",
        }
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert expected_tables <= tables
        assert "0001_education_foundation" in applied

        expected_indexes = {
            "idx_education_students_org",
            "idx_education_parents_org",
            "idx_education_admissions_org",
            "idx_education_attendance_org",
            "idx_education_fees_org",
            "idx_education_site_content_org",
        }
        indexes = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        assert expected_indexes <= indexes

        organization_id = connection.execute(
            "INSERT INTO organizations (code, name, industry) VALUES ('TEST', 'Test', 'education')"
        ).lastrowid
        student_id = connection.execute(
            "INSERT INTO education_students (organization_id, first_name, last_name) "
            "VALUES (?, 'Ada', 'Test')",
            (organization_id,),
        ).lastrowid
        connection.execute(
            "INSERT INTO education_attendance "
            "(organization_id, student_id, attendance_date, status) VALUES (?, ?, '2026-01-01', 'present')",
            (organization_id, student_id),
        )
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        connection.close()
