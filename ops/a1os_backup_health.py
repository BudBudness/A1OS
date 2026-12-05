#!/usr/bin/env python3
"""Read-only A1OS local and remote backup health gate."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("A1OS_ROOT", Path(__file__).resolve().parent.parent))
DB = Path(os.environ.get("A1OS_DB_PATH", ROOT / "data/a1os.db"))
BACKUPS = Path(os.environ.get("A1OS_BACKUP_DIR", ROOT / "backups"))
REPLICA = Path(os.environ.get("A1OS_REPLICA_DB", ROOT / "replica/a1os-replica.db"))
BACKUP_MAX_AGE = int(os.environ.get("A1OS_BACKUP_MAX_AGE_SECONDS", "86400"))
REPLICA_MAX_AGE = int(os.environ.get("A1OS_REPLICA_MAX_AGE_SECONDS", "900"))
REMOTE = os.environ.get("A1OS_BACKUP_REMOTE", "").strip()

def inspect_db(path):
    if not path.is_file():
        return {"status": "missing", "path": str(path)}
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
        return {
            "status": "healthy" if integrity == "ok" else "corrupt",
            "path": str(path), "integrity": integrity,
            "size_bytes": path.stat().st_size,
            "age_seconds": max(0, int(time.time() - path.stat().st_mtime)),
        }
    except Exception as exc:
        return {"status": "error", "path": str(path), "error": str(exc)}

def inspect_remote():
    if not REMOTE:
        return {"status": "not_configured", "connectivity_checked": False}
    try:
        result = subprocess.run(
            ["rclone", "lsf", "--files-only", REMOTE.rstrip("/") + "/a1os/"],
            capture_output=True, text=True, timeout=45
        )
        if result.returncode:
            return {
                "status": "unreachable", "connectivity_checked": True,
                "error": result.stderr.strip()[-1000:]
            }
        names = set(result.stdout.splitlines())
        pairs = [
            n for n in names
            if re.fullmatch(r"a1os-\d{8}T\d{6}Z\.db", n)
            and n + ".sha256" in names
        ]
        if not pairs:
            return {
                "status": "empty_or_unverified", "connectivity_checked": True,
                "backup_pairs": 0
            }
        newest = max(pairs)
        stamp = newest.removeprefix("a1os-").removesuffix(".db")
        dt = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        age = max(0, int(time.time() - dt.timestamp()))
        return {
            "status": "healthy" if age <= BACKUP_MAX_AGE else "stale",
            "connectivity_checked": True,
            "backup_pairs": len(pairs),
            "newest_backup": newest,
            "age_seconds": age,
        }
    except Exception as exc:
        return {"status": "error", "connectivity_checked": False, "error": str(exc)}

def main():
    db = inspect_db(DB)
    replica = inspect_db(REPLICA)
    candidates = sorted(
        set(BACKUPS.glob("*.sqlite")) |
        set(BACKUPS.glob("*.db")) |
        set(BACKUPS.glob("**/*.sqlite")) |
        set(BACKUPS.glob("**/*.db")),
        key=lambda p: p.stat().st_mtime if p.exists() else 0,
        reverse=True,
    ) if BACKUPS.exists() else []
    backup_results = [inspect_db(p) for p in candidates]
    valid = [x for x in backup_results if x.get("status") == "healthy"]
    latest = valid[0] if valid else None
    backup_ok = bool(latest and latest["age_seconds"] <= BACKUP_MAX_AGE)
    replica_ok = bool(
        replica.get("status") == "healthy"
        and replica.get("age_seconds", REPLICA_MAX_AGE + 1) <= REPLICA_MAX_AGE
    )
    db_ok = db.get("status") == "healthy"
    remote = inspect_remote()
    remote_ok = remote.get("status") == "healthy"
    checks = {
        "live_database": "pass" if db_ok else "fail",
        "local_backup": "pass" if backup_ok else "fail",
        "local_replica": "pass" if replica_ok else "fail",
        "remote_destination": (
            "not_configured" if not REMOTE else "pass" if remote_ok else "fail"
        ),
    }
    overall = (
        "failed" if not db_ok or not backup_ok or not replica_ok
        else "degraded" if not remote_ok
        else "ready"
    )
    report = {
        "overall": overall,
        "generated_at_epoch": int(time.time()),
        "thresholds_seconds": {
            "backup_max_age": BACKUP_MAX_AGE,
            "replica_max_age": REPLICA_MAX_AGE,
        },
        "checks": checks,
        "live_database": db,
        "latest_valid_backup": latest,
        "backup_files_checked": len(backup_results),
        "replica": replica,
        "remote_destination": remote,
        "remote_name": REMOTE or None,
        "remote_connectivity_checked": remote.get("connectivity_checked", False),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if overall == "ready" else 2 if overall == "degraded" else 1

if __name__ == "__main__":
    sys.exit(main())
