"""Regression tests for the platform SQLite connection boundary."""
import sqlite3

from a1os_platform.storage.sqlite import connect


def test_connection_uses_row_objects_and_enforces_foreign_keys(tmp_path):
    database = tmp_path / "platform.db"
    connection = connect(database)
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        connection.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        connection.execute(
            "CREATE TABLE child (parent_id INTEGER REFERENCES parent(id))"
        )
        try:
            connection.execute("INSERT INTO child(parent_id) VALUES (999)")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("foreign-key violation was not rejected")

        connection.execute("INSERT INTO parent(id) VALUES (1)")
        row = connection.execute("SELECT id FROM parent").fetchone()
        assert row["id"] == 1
    finally:
        connection.close()


def test_connection_uses_autocommit_mode(tmp_path):
    connection = connect(tmp_path / "platform.db")
    try:
        assert connection.isolation_level is None
    finally:
        connection.close()
