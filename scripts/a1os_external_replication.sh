#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

SCRIPT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${A1OS_ROOT:-$SCRIPT_ROOT}"
DB="$ROOT/data/a1os.db"
REMOTE_DIR="${A1OS_REMOTE_BACKUP_DIR:-$HOME/A1OS_EXTERNAL_BACKUP}"
STATE_DIR="$ROOT/state"
LOG_DIR="$ROOT/logs"
LOCK_DIR="$ROOT/.locks"
STATE="$STATE_DIR/external-replication-status"
LOG="$LOG_DIR/external-replication.log"
RETENTION="${A1OS_BACKUP_RETENTION:-14}"

[[ "$RETENTION" =~ ^[1-9][0-9]*$ ]] || {
    echo "INVALID_BACKUP_RETENTION=$RETENTION" >&2
    exit 2
}
command -v sqlite3 >/dev/null || {
    echo "DEPENDENCY_MISSING=sqlite3" >&2
    exit 2
}
command -v flock >/dev/null || {
    echo "DEPENDENCY_MISSING=flock" >&2
    exit 2
}

mkdir -p "$REMOTE_DIR" "$STATE_DIR" "$LOG_DIR" "$LOCK_DIR" "$ROOT/recovery"
chmod 700 "$REMOTE_DIR" "$STATE_DIR" "$LOCK_DIR" "$ROOT/recovery"

exec 9>"$LOCK_DIR/external-replication.lock"
flock -n 9 || {
    echo "EXTERNAL_REPLICATION=ALREADY_RUNNING"
    exit 0
}

log() {
    printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"
}

if [ ! -f "$DB" ]; then
    log "EXTERNAL_REPLICATION_FAILED reason=PRIMARY_DATABASE_MISSING"
    echo "EXTERNAL_REPLICATION=FAIL"
    exit 1
fi

STAMP="$(date -u +%Y%m%dT%H%M%S)"
BACKUP="$(mktemp "$REMOTE_DIR/a1os-${STAMP}.XXXXXX.db")"
VERIFY="$(mktemp "$ROOT/recovery/.external-restore.XXXXXX.db")"
STATUS_TMP="$(mktemp "$STATE_DIR/.external-status.XXXXXX")"

cleanup() {
    rm -f "$VERIFY" "$STATUS_TMP"
}
trap cleanup EXIT

if ! sqlite3 "$DB" ".backup '$BACKUP'"; then
    rm -f "$BACKUP"
    log "EXTERNAL_REPLICATION_FAILED reason=SQLITE_BACKUP_FAILED"
    exit 1
fi

if [ "$(sqlite3 "$BACKUP" "PRAGMA integrity_check;" 2>/dev/null || true)" != "ok" ]; then
    rm -f "$BACKUP"
    log "EXTERNAL_REPLICATION_FAILED reason=BACKUP_INTEGRITY_FAILED"
    exit 1
fi

if ! sqlite3 "$BACKUP" ".backup '$VERIFY'"; then
    rm -f "$BACKUP"
    log "EXTERNAL_REPLICATION_FAILED reason=RESTORE_REHEARSAL_FAILED"
    exit 1
fi

if [ "$(sqlite3 "$VERIFY" "PRAGMA integrity_check;" 2>/dev/null || true)" != "ok" ]; then
    rm -f "$BACKUP"
    log "EXTERNAL_REPLICATION_FAILED reason=RESTORE_INTEGRITY_FAILED"
    exit 1
fi

sha256sum "$BACKUP" > "$BACKUP.sha256"
chmod 600 "$BACKUP" "$BACKUP.sha256"
sha256sum -c "$BACKUP.sha256" >/dev/null

cat > "$STATUS_TMP" <<EOF
STATUS=healthy
PRIMARY_DB=$DB
BACKUP=$BACKUP
EXTERNAL_BACKUP=$BACKUP
BACKUP_SHA256=$(cut -d' ' -f1 "$BACKUP.sha256")
BACKUP_INTEGRITY=ok
RESTORE_VALIDATION=PASS
LAST_SUCCESS=$(date -u +%Y-%m-%dT%H:%M:%SZ)
RETENTION_CONFIGURED=$RETENTION
RETENTION_POLICY=MANUAL_ONLY
BACKUP_LOCATION=LOCAL_DIRECTORY
EOF
chmod 600 "$STATUS_TMP"
mv -f "$STATUS_TMP" "$STATE"

# Automatic retention deletion is deliberately disabled.

log "EXTERNAL_REPLICATION_SUCCESS backup=$BACKUP"
echo "EXTERNAL_REPLICATION=PASS"
echo "BACKUP=$BACKUP"
echo "RESTORE_VALIDATION=PASS"
echo "RETENTION_POLICY=MANUAL_ONLY"
