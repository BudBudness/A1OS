"""Non-destructive backup/restore rehearsal tests."""
import importlib.util
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "ops" / "a1os-backup-restore-rehearsal.py"
SPEC = importlib.util.spec_from_file_location("a1os_backup_restore_rehearsal", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_rehearsal_restores_into_isolated_database_and_preserves_source(tmp_path):
    source = tmp_path / "source.sqlite"
    with sqlite3.connect(source) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        db.execute("CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL REFERENCES parent(id))")
        db.execute("INSERT INTO parent VALUES (1, 'control-plane')")
        db.execute("INSERT INTO child VALUES (1, 1)")
    before = source.read_bytes()

    evidence = MODULE.rehearse(source, tmp_path / "backups")

    assert evidence["result"] == "PASS"
    assert evidence["mode"] == "non-destructive"
    assert evidence["source_modified"] is False
    assert evidence["source_logical_sha256"] == evidence["backup_logical_sha256"]
    assert evidence["source_logical_sha256"] == evidence["restored_logical_sha256"]
    assert evidence["source_logical_sha256"] == evidence["rollback_logical_sha256"]
    assert evidence["rollback_rehearsal"] == "PASS"
    assert Path(evidence["backup_file"]).is_file()
    assert Path(evidence["evidence_file"]).is_file()
    assert source.read_bytes() == before


def test_rehearsal_rejects_invalid_source_database(tmp_path):
    source = tmp_path / "invalid.sqlite"
    source.write_text("not a sqlite database", encoding="utf-8")
    try:
        MODULE.rehearse(source, tmp_path / "backups")
    except sqlite3.DatabaseError:
        pass
    else:
        raise AssertionError("invalid source database must fail closed")
