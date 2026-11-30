#!/usr/bin/env python3
"""Non-destructive SQLite backup/restore rehearsal for an existing A1OS database.

Creates a verified backup, restores it only into a temporary database, compares
logical contents, and never opens the source database for writes.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path


def logical_digest(connection: sqlite3.Connection) -> str:
    digest = hashlib.sha256()
    for statement in connection.iterdump():
        digest.update(statement.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def verify_database(connection: sqlite3.Connection) -> None:
    integrity = connection.execute("PRAGMA integrity_check").fetchone()
    if not integrity or integrity[0] != "ok":
        raise RuntimeError(f"integrity_check failed: {integrity!r}")
    violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise RuntimeError(f"foreign_key_check found {len(violations)} violation(s)")


def rehearse(source: Path, backup_dir: Path) -> dict:
    source = source.expanduser().resolve(strict=True)
    if not source.is_file():
        raise RuntimeError("source database is not a regular file")
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(backup_dir, 0o700)
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    backup = backup_dir / f"a1os-restore-rehearsal-{stamp}.sqlite"
    source_uri = f"file:{source.as_posix()}?mode=ro"
    with sqlite3.connect(source_uri, uri=True) as source_db:
        verify_database(source_db)
        source_digest = logical_digest(source_db)
        with sqlite3.connect(backup) as backup_db:
            source_db.backup(backup_db)
            verify_database(backup_db)
            backup_digest = logical_digest(backup_db)
    os.chmod(backup, 0o600)
    if source_digest != backup_digest:
        raise RuntimeError("backup logical-content digest differs from source")

    with tempfile.TemporaryDirectory(prefix="a1os-restore-rehearsal-") as temp:
        restored = Path(temp) / "restored.sqlite"
        with sqlite3.connect(backup) as backup_db, sqlite3.connect(restored) as restored_db:
            backup_db.backup(restored_db)
            verify_database(restored_db)
            restored_digest = logical_digest(restored_db)
            # Simulate a failed release against the isolated restore target only.
            restored_db.execute("CREATE TABLE __a1os_rollback_probe (id INTEGER PRIMARY KEY)")
            restored_db.commit()
            backup_db.backup(restored_db)
            verify_database(restored_db)
            rollback_digest = logical_digest(restored_db)
        if restored_digest != source_digest or rollback_digest != source_digest:
            raise RuntimeError("restore/rollback logical-content digest differs from source")

    evidence = {
        "result": "PASS",
        "mode": "non-destructive",
        "source_database": str(source),
        "backup_file": str(backup),
        "source_logical_sha256": source_digest,
        "backup_logical_sha256": backup_digest,
        "restored_logical_sha256": restored_digest,
        "rollback_logical_sha256": rollback_digest,
        "rollback_rehearsal": "PASS",
        "source_modified": False,
        "restore_target": "temporary-isolated-database",
        "verified_at_utc": datetime.datetime.now(datetime.UTC).isoformat(),
    }
    evidence_path = backup.with_suffix(".evidence.json")
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    os.chmod(evidence_path, 0o600)
    evidence["evidence_file"] = str(evidence_path)
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.environ.get("A1OS_PLATFORM_DB"))
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--backup-dir", type=Path)
    args = parser.parse_args()
    if args.db is None:
        args.db = args.root / "runtime/a1os-platform-api/deployments/a1os-platform/data/a1os-platform.db"
    backup_dir = args.backup_dir or (args.root / "backups/restore-rehearsal")
    try:
        print(json.dumps(rehearse(args.db, backup_dir), indent=2))
    except (OSError, sqlite3.Error, RuntimeError) as exc:
        print(json.dumps({"result": "FAIL", "error": f"{type(exc).__name__}: {exc}"}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
