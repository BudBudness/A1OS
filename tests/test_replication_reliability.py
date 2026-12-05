import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SQLITE3 = shutil.which("sqlite3")
BASH = shutil.which("bash")


def make_db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS sample (id INTEGER PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO sample(value) VALUES ('verified')")


def run_script(script, env):
    return subprocess.run(
        [BASH, str(ROOT / script)],
        cwd=ROOT,
        env={**os.environ, **env},
        text=True,
        capture_output=True,
        timeout=20,
    )


@pytest.mark.skipif(not SQLITE3 or not BASH, reason="sqlite3 CLI or bash unavailable")
def test_continuous_replication_one_shot_is_atomic_and_valid(tmp_path):
    make_db(tmp_path / "data/a1os.db")
    result = run_script(
        "scripts/a1os_continuous_replication.sh",
        {
            "A1OS_ROOT": str(tmp_path),
            "A1OS_REPLICATION_ONCE": "1",
        },
    )
    assert result.returncode == 0, result.stderr + result.stdout
    replica = tmp_path / "replica/a1os-replica.db"
    assert replica.is_file()
    with sqlite3.connect(replica) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT value FROM sample").fetchone()[0] == "verified"
    status = (tmp_path / "state/replication-status").read_text()
    assert "STATUS=healthy" in status
    assert "REPLICA_INTEGRITY=ok" in status
    assert "SECONDS_SINCE_LAST_SUCCESS=0" in status
    assert "REPLICATION_LAG_SECONDS=" not in status


@pytest.mark.skipif(not SQLITE3 or not BASH, reason="sqlite3 CLI or bash unavailable")
def test_external_replication_validates_backup_and_checksum(tmp_path):
    make_db(tmp_path / "data/a1os.db")
    remote = tmp_path / "external"
    result = run_script(
        "scripts/a1os_external_replication.sh",
        {
            "A1OS_ROOT": str(tmp_path),
            "A1OS_REMOTE_BACKUP_DIR": str(remote),
            "A1OS_BACKUP_RETENTION": "2",
        },
    )
    assert result.returncode == 0, result.stderr + result.stdout
    backups = list(remote.glob("a1os-*.db"))
    assert len(backups) == 1
    backup = backups[0]
    assert backup.with_suffix(".db.sha256").is_file()
    check = subprocess.run(
        ["sha256sum", "-c", str(backup) + ".sha256"],
        text=True,
        capture_output=True,
    )
    assert check.returncode == 0, check.stderr
    with sqlite3.connect(backup) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    status = (tmp_path / "state/external-replication-status").read_text()
    assert "RESTORE_VALIDATION=PASS" in status
    assert "BACKUP_LOCATION=LOCAL_DIRECTORY" in status


def test_failover_check_does_not_claim_success_without_owned_process(tmp_path):
    result = run_script(
        "ops/a1os_failover_check.sh",
        {
            "A1OS_ROOT": str(tmp_path / "not-running-runtime"),
            "A1OS_PORT": "1",
        },
    )
    assert result.returncode != 0
    assert "NO_PROCESS_OWNED_BY_EXPECTED_ROOT" in result.stdout
