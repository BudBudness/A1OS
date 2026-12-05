import os
import sqlite3
import time


def health_snapshot():
    root = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../..")
    )
    database = os.path.join(root, "data", "a1os.db")

    snapshot = {
        "status": "degraded",
        "runtime": root,
        "timestamp": time.time(),
        "database": {
            "path": database,
            "exists": os.path.isfile(database),
            "integrity": "unknown",
        },
    }

    if not snapshot["database"]["exists"]:
        snapshot["error"] = "Database file does not exist"
        return snapshot

    try:
        uri = "file:" + database + "?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=5) as con:
            row = con.execute("PRAGMA integrity_check").fetchone()
            integrity = row[0] if row else "unknown"

        snapshot["database"]["integrity"] = integrity
        snapshot["status"] = "healthy" if integrity == "ok" else "degraded"
    except Exception as exc:
        snapshot["database"]["integrity"] = f"error: {exc}"
        snapshot["error"] = str(exc)

    return snapshot


__all__ = ["health_snapshot"]
