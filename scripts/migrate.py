import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("A1OS_DB_PATH", ROOT / "data" / "a1os.db"))
MIGRATIONS = ROOT / "migrations"

def statements(source):
    buffer = ""
    for line in source.splitlines():
        buffer += line + "\n"
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            buffer = ""
            if statement:
                yield statement
    if buffer.strip():
        raise RuntimeError("Incomplete SQL statement in migration")

def apply_statement(conn, statement):
    clean = " ".join(
        line.strip()
        for line in statement.splitlines()
        if not line.lstrip().startswith("--")
    )
    tokens = clean.split()

    if (
        len(tokens) >= 6
        and tokens[0].upper() == "ALTER"
        and tokens[1].upper() == "TABLE"
        and tokens[3].upper() == "ADD"
        and tokens[4].upper() == "COLUMN"
    ):
        table = tokens[2].strip('"`[]')
        column = tokens[5].strip('"`[]')
        columns = {
            row[1] for row in conn.execute(
                f'PRAGMA table_info("{table}")'
            )
        }
        if column in columns:
            print(f"SKIP EXISTING COLUMN {table}.{column}")
            return

    conn.execute(statement)

def main():
    if not DB.parent.exists():
        raise RuntimeError(f"Database directory does not exist: {DB.parent}")

    conn = sqlite3.connect(DB, timeout=30, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        for path in sorted(MIGRATIONS.glob("*.sql")):
            version = path.name
            exists = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version=?",
                (version,),
            ).fetchone()

            if exists:
                print(f"SKIP {version}")
                continue

            conn.execute("BEGIN IMMEDIATE")
            try:
                for statement in statements(path.read_text()):
                    apply_statement(conn, statement)

                conn.execute(
                    "INSERT INTO schema_migrations(version) VALUES (?)",
                    (version,),
                )
                conn.execute("COMMIT")
                print(f"APPLIED {version}")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"Database integrity failure: {result}")

        print("DATABASE:", DB)
        print("INTEGRITY:", result)
        print("MIGRATIONS:", conn.execute(
            "SELECT version, applied_at FROM schema_migrations ORDER BY version"
        ).fetchall())
    finally:
        conn.close()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"MIGRATION_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
