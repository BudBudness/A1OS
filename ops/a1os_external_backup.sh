#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="${A1OS_ROOT:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)}"
DB="$ROOT/data/a1os.db"
BACKUP_DIR="$ROOT/backups"
STATE_DIR="$ROOT/state"
RECOVERY_DIR="$ROOT/recovery"
REMOTE="${A1OS_BACKUP_REMOTE:-}"
RETENTION="${A1OS_BACKUP_RETENTION:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP="$BACKUP_DIR/a1os-$STAMP.db"
STAGE="$BACKUP_DIR/.gdrive-stage-$STAMP"
VERIFY="$RECOVERY_DIR/.restore-$STAMP.db"
LOG="$ROOT/logs/a1os-external-backup.log"
LOCK="$STATE_DIR/external-backup.lock"

for cmd in sqlite3 sha256sum flock python3; do
    command -v "$cmd" >/dev/null || {
        echo "DEPENDENCY_MISSING=$cmd" >&2
        exit 2
    }
done

[[ "$RETENTION" =~ ^[1-9][0-9]*$ ]] || {
    echo "INVALID_RETENTION=$RETENTION" >&2
    exit 2
}

mkdir -p "$BACKUP_DIR" "$STATE_DIR" "$RECOVERY_DIR" "$ROOT/logs"
chmod 700 "$BACKUP_DIR" "$STATE_DIR" "$RECOVERY_DIR"

exec 9>"$LOCK"
flock -n 9 || {
    echo "BACKUP=ALREADY_RUNNING"
    exit 0
}

cleanup() {
    rm -f "$VERIFY"
    rm -rf "$STAGE"
}
trap cleanup EXIT

log() {
    printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"
}

[[ -f "$DB" ]] || {
    log "BACKUP_FAILED reason=DATABASE_MISSING"
    echo "BACKUP=FAIL DATABASE_MISSING" >&2
    exit 1
}

# Consistent SQLite online backup.
sqlite3 "$DB" ".backup '$BACKUP'"
[[ "$(sqlite3 "$BACKUP" 'PRAGMA integrity_check;')" == "ok" ]]
chmod 600 "$BACKUP"

# Restore rehearsal into a separate temporary database.
sqlite3 "$BACKUP" ".backup '$VERIFY'"
[[ "$(sqlite3 "$VERIFY" 'PRAGMA integrity_check;')" == "ok" ]]
rm -f "$VERIFY"

# Generate and validate checksum.
sha256sum "$BACKUP" > "$BACKUP.sha256"
chmod 600 "$BACKUP.sha256"
(cd "$BACKUP_DIR" && sha256sum -c "$(basename "$BACKUP").sha256")

REMOTE_RESULT="not_configured"
REMOTE_CHECKED="false"

if [[ -n "$REMOTE" ]]; then
    command -v rclone >/dev/null || {
        echo "DEPENDENCY_MISSING=rclone" >&2
        exit 2
    }

    mkdir -p "$STAGE"
    cp "$BACKUP" "$BACKUP.sha256" "$STAGE/"

    # Upload both files and verify the remote copies.
    rclone copy "$STAGE" "$REMOTE/a1os/" --immutable
    rclone check "$STAGE" "$REMOTE/a1os/" --one-way

    REMOTE_RESULT="verified"
    REMOTE_CHECKED="true"
fi

# Publish machine-readable status only after all required checks pass.
python3 - "$STATE_DIR/external-backup-status.json" \
    "$BACKUP" "$REMOTE" "$REMOTE_RESULT" "$REMOTE_CHECKED" "$RETENTION" <<'PY'
import json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path

path, backup, remote, result, checked, retention = sys.argv[1:]
p = Path(backup)
data = {
    "status": "healthy" if result == "verified" else "degraded",
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "generated_at_epoch": int(time.time()),
    "backup": str(p),
    "backup_size_bytes": p.stat().st_size,
    "sha256": Path(str(p) + ".sha256").read_text().split()[0],
    "integrity": "ok",
    "restore_validation": "PASS",
    "remote": remote or None,
    "remote_status": result,
    "remote_connectivity_checked": checked == "true",
    "retention": int(retention),
}
tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump(data, f, indent=2)
    f.write("\n")
os.chmod(tmp, 0o600)
os.replace(tmp, path)
PY

log "BACKUP_SUCCESS backup=$BACKUP remote=$REMOTE_RESULT"
echo "BACKUP=PASS"
echo "BACKUP_FILE=$BACKUP"
echo "BACKUP_INTEGRITY=ok"
echo "RESTORE_VALIDATION=PASS"
echo "SHA256=PASS"
echo "REMOTE=$REMOTE_RESULT"
echo "REMOTE_CHECKED=$REMOTE_CHECKED"
