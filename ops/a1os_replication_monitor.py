#!/usr/bin/env python3
import json
import os
import sys
import time
from pathlib import Path

root = Path(os.environ.get("A1OS_ROOT", Path(__file__).resolve().parent.parent))
replica = Path(os.environ.get("A1OS_REPLICA_DB", root / "replica/a1os-replica.db"))
status = Path(os.environ.get("A1OS_REPLICATION_STATUS", root / "state/replication-status.json"))
limit = int(os.environ.get("A1OS_REPLICA_MAX_AGE_SECONDS", "900"))

if not replica.is_file():
    print("REPLICATION_ALERT=REPLICA_MISSING")
    sys.exit(1)

age = max(0, int(time.time() - replica.stat().st_mtime))
try:
    data = json.loads(status.read_text())
except Exception:
    data = {}

if age > limit or data.get("status") != "healthy":
    print(f"REPLICATION_ALERT=STALE OR UNHEALTHY AGE_SECONDS={age} LIMIT={limit}")
    sys.exit(1)

print(f"REPLICATION_MONITOR=PASS AGE_SECONDS={age} LIMIT={limit}")
