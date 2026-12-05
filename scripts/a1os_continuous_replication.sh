#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

SCRIPT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${A1OS_ROOT:-$SCRIPT_ROOT}"
PRIMARY_DB="$ROOT/data/a1os.db"
REPLICA_DIR="$ROOT/replica"
REPLICA_DB="$REPLICA_DIR/a1os-replica.db"
STATE_DIR="$ROOT/state"
LOG_DIR="$ROOT/logs"
LOCK_DIR="$ROOT/.locks"
STATUS="$STATE_DIR/replication-status"
LOG="$LOG_DIR/replication.log"
PIDFILE="$STATE_DIR/a1os-replication.pid"

INTERVAL="${A1OS_REPLICATION_INTERVAL:-10}"
ONCE="${A1OS_REPLICATION_ONCE:-0}"

for value in "$INTERVAL"; do
    [[ "$value" =~ ^[1-9][0-9]*$ ]] || {
        echo "INVALID_REPLICATION_INTERVAL=$value" >&2
        exit 2
    }
done

command -v sqlite3 >/dev/null || {
    echo "DEPENDENCY_MISSING=sqlite3" >&2
    exit 2
}
command -v flock >/dev/null || {
    echo "DEPENDENCY_MISSING=flock" >&2
    exit 2
}

mkdir -p "$REPLICA_DIR" "$STATE_DIR" "$LOG_DIR" "$LOCK_DIR"
chmod 700 "$REPLICA_DIR" "$STATE_DIR" "$LOCK_DIR"

exec 9>"$LOCK_DIR/replication.lock"
flock -n 9 || {
    echo "REPLICATION_WORKER=ALREADY_RUNNING"
    exit 0
}

log() {
    printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*" >> "$LOG"
}

write_status() {
    local status="$1" reason="$2" synced="$3" tmp
    tmp="$(mktemp "$STATE_DIR/.replication-status.XXXXXX")"
    {
        printf 'STATUS=%s\n' "$status"
        printf 'PRIMARY_DB=%s\n' "$PRIMARY_DB"
        printf 'REPLICA_DB=%s\n' "$REPLICA_DB"
        printf 'REPLICA_INTEGRITY=%s\n' "$4"
        printf 'LAST_SUCCESS=%s\n' "$synced"
        printf 'LAST_ATTEMPT=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf 'LAST_ERROR=%s\n' "$reason"
        printf 'SECONDS_SINCE_LAST_SUCCESS=%s\n' "${5:-unknown}"
    } > "$tmp"
    chmod 600 "$tmp"
    mv -f "$tmp" "$STATUS"
}

replicate() {
    local tmp integrity synced age
    if [ ! -f "$PRIMARY_DB" ]; then
        write_status degraded "PRIMARY_DATABASE_MISSING" unknown unknown
        log "REPLICATION_FAILED reason=PRIMARY_DATABASE_MISSING"
        return 1
    fi

    tmp="$(mktemp "$REPLICA_DIR/.a1os-replica.XXXXXX")"
    if ! sqlite3 "$PRIMARY_DB" ".backup '$tmp'"; then
        rm -f "$tmp"
        write_status degraded "SQLITE_BACKUP_FAILED" unknown unknown
        log "REPLICATION_FAILED reason=SQLITE_BACKUP_FAILED"
        return 1
    fi

    integrity="$(sqlite3 "$tmp" "PRAGMA integrity_check;" 2>/dev/null || true)"
    if [ "$integrity" != "ok" ]; then
        rm -f "$tmp"
        write_status degraded "REPLICA_INTEGRITY_CHECK_FAILED" "$integrity" unknown
        log "REPLICATION_FAILED reason=REPLICA_INTEGRITY_CHECK_FAILED"
        return 1
    fi

    chmod 600 "$tmp"
    mv -f "$tmp" "$REPLICA_DB"

    synced="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    age="$(date +%s)"
    write_status healthy "" "$synced" ok 0
    log "REPLICATION_SUCCESS replica=$REPLICA_DB"
}

echo $$ > "$PIDFILE"
trap 'rm -f "$PIDFILE"' EXIT

while true; do
    if replicate; then
        [ "$ONCE" = "1" ] && break
    else
        [ "$ONCE" = "1" ] && exit 1
    fi
    sleep "$INTERVAL"
done

cat "$STATUS"
