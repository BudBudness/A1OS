#!/usr/bin/env python3
import argparse
import fcntl
import json
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("A1OS_ROOT", Path(__file__).resolve().parent.parent))
SOURCE = Path(os.environ.get("A1OS_DB_PATH", ROOT / "data/a1os.db"))
REPLICA = Path(os.environ.get("A1OS_REPLICA_DB", ROOT / "replica/a1os-replica.db"))
STATE = Path(os.environ.get("A1OS_REPLICATION_STATUS", ROOT / "state/replication-status.json"))
LOCK = Path(os.environ.get("A1OS_REPLICATION_LOCK", ROOT / "state/replication.lock"))
MAX_AGE = int(os.environ.get("A1OS_REPLICA_MAX_AGE_SECONDS", "900"))


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write_status(data):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".replication-status-", dir=STATE.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, STATE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def replicate():
    started = time.time()
    REPLICA.parent.mkdir(parents=True, exist_ok=True)
    LOCK.parent.mkdir(parents=True, exist_ok=True)

    with open(LOCK, "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 3

        attempt = timestamp()
        temp_path = None
        try:
            if not SOURCE.is_file():
                raise FileNotFoundError(f"Source database missing: {SOURCE}")

            fd, temp_name = tempfile.mkstemp(
                prefix=".a1os-replica-", dir=REPLICA.parent
            )
            os.close(fd)
            temp_path = Path(temp_name)

            src = sqlite3.connect(SOURCE.resolve().as_uri() + "?mode=ro", uri=True)
            dst = sqlite3.connect(temp_path)
            try:
                src.backup(dst)
                integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
                if integrity != "ok":
                    raise RuntimeError(f"Replica integrity failed: {integrity}")
                dst.commit()
            finally:
                dst.close()
                src.close()

            os.chmod(temp_path, 0o600)
            with open(temp_path, "rb") as f:
                os.fsync(f.fileno())
            os.replace(temp_path, REPLICA)
            temp_path = None

            now = time.time()
            data = {
                "status": "healthy",
                "last_attempt": attempt,
                "last_success": timestamp(),
                "last_success_epoch": int(now),
                "replica_age_seconds": 0,
                "max_replica_age_seconds": MAX_AGE,
                "integrity": "ok",
                "source": str(SOURCE),
                "replica": str(REPLICA),
                "size_bytes": REPLICA.stat().st_size,
                "duration_seconds": round(now - started, 3),
                "last_error": None,
                "alert": False,
            }
            write_status(data)
            print("REPLICATION=PASS", flush=True)
            return 0

        except Exception as exc:
            previous = {}
            if STATE.exists():
                try:
                    previous = json.loads(STATE.read_text())
                except Exception:
                    pass
            previous.update({
                "status": "failed",
                "last_attempt": attempt,
                "last_error": str(exc),
                "alert": True,
                "max_replica_age_seconds": MAX_AGE,
            })
            write_status(previous)
            print(f"REPLICATION=FAIL ERROR={exc}", file=sys.stderr, flush=True)
            return 1
        finally:
            if temp_path and temp_path.exists():
                temp_path.unlink()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    args = parser.parse_args()

    if args.interval < 1:
        parser.error("interval must be positive")

    if args.once:
        return replicate()

    print(f"REPLICATION_WORKER=STARTED INTERVAL={args.interval}s", flush=True)
    while True:
        replicate()
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
