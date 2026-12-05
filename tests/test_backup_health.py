import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "ops/a1os_backup_health.py"


def make_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS sample (id INTEGER)")
    con.execute("INSERT INTO sample VALUES (1)")
    con.commit()
    con.close()


def run_gate(tmp_path, remote=""):
    env = os.environ.copy()
    root = tmp_path / "root"
    env.update({
        "A1OS_ROOT": str(root),
        "A1OS_DB_PATH": str(root / "data/a1os.db"),
        "A1OS_BACKUP_DIR": str(root / "backups"),
        "A1OS_REPLICA_DB": str(root / "replica/a1os-replica.db"),
        "A1OS_BACKUP_REMOTE": remote,
    })
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        env=env, capture_output=True, text=True
    )
    return result, json.loads(result.stdout)


def test_healthy_local_state_without_remote_is_degraded(tmp_path):
    result, report = run_gate(tmp_path)
    root = tmp_path / "root"
    make_db(root / "data/a1os.db")
    make_db(root / "backups/backup.sqlite")
    make_db(root / "replica/a1os-replica.db")

    result, report = run_gate(tmp_path)
    assert result.returncode == 2
    assert report["overall"] == "degraded"
    assert report["checks"]["live_database"] == "pass"
    assert report["checks"]["local_backup"] == "pass"
    assert report["checks"]["local_replica"] == "pass"
    assert report["remote_connectivity_checked"] is False


def test_missing_replica_fails_gate(tmp_path):
    root = tmp_path / "root"
    make_db(root / "data/a1os.db")
    make_db(root / "backups/backup.sqlite")

    result, report = run_gate(tmp_path, "gdrive:a1os")
    assert result.returncode == 1
    assert report["checks"]["local_replica"] == "fail"


def test_missing_backup_fails_gate(tmp_path):
    root = tmp_path / "root"
    make_db(root / "data/a1os.db")
    make_db(root / "replica/a1os-replica.db")

    result, report = run_gate(tmp_path, "gdrive:a1os")
    assert result.returncode == 1
    assert report["checks"]["local_backup"] == "fail"
