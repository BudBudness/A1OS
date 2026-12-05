import fcntl
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts/a1os_replication_worker.py"


def setup_env(tmp_path):
    source = tmp_path / "source.db"
    con = sqlite3.connect(source)
    con.execute("CREATE TABLE sample (value INTEGER)")
    con.execute("INSERT INTO sample VALUES (42)")
    con.commit()
    con.close()

    env = os.environ.copy()
    env.update({
        "A1OS_DB_PATH": str(source),
        "A1OS_REPLICA_DB": str(tmp_path / "replica/replica.db"),
        "A1OS_REPLICATION_STATUS": str(tmp_path / "state/status.json"),
        "A1OS_REPLICATION_LOCK": str(tmp_path / "state/worker.lock"),
    })
    return env


def run(env):
    return subprocess.run(
        [sys.executable, str(WORKER), "--once"],
        env=env, capture_output=True, text=True
    )


def test_replication_creates_verified_replica(tmp_path):
    env = setup_env(tmp_path)
    result = run(env)
    assert result.returncode == 0, result.stderr
    replica = Path(env["A1OS_REPLICA_DB"])
    con = sqlite3.connect(replica)
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert con.execute("SELECT value FROM sample").fetchone()[0] == 42
    con.close()
    assert Path(env["A1OS_REPLICATION_STATUS"]).exists()


def test_missing_source_records_failure(tmp_path):
    env = setup_env(tmp_path)
    Path(env["A1OS_DB_PATH"]).unlink()
    result = run(env)
    assert result.returncode == 1
    assert "failed" in Path(env["A1OS_REPLICATION_STATUS"]).read_text()


def test_concurrent_worker_is_rejected(tmp_path):
    env = setup_env(tmp_path)
    lock_path = Path(env["A1OS_REPLICATION_LOCK"])
    lock_path.parent.mkdir(parents=True)
    with open(lock_path, "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = run(env)
    assert result.returncode == 3
