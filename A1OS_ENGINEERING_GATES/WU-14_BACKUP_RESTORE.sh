#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

source "$(dirname "$0")/GATE_LIB.sh"

start_gate "WU-14_BACKUP_RESTORE" "BACKUP / RESTORE"
require_cmd sqlite3

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP="$EVIDENCE/a1os-platform-backup-$STAMP.db"
RESTORED="$EVIDENCE/a1os-platform-restored-$STAMP.db"
cleanup() {
    rm -f "$BACKUP" "$RESTORED"
}
trap cleanup EXIT

sqlite3 "$DB" ".backup '$BACKUP'"
[ -s "$BACKUP" ] || die "Backup file was not created"
sqlite3 "$BACKUP" "PRAGMA integrity_check;" | grep -qx "ok" ||
    die "Backup integrity failed"
BACKUP_FK_COUNT="$(sqlite3 "$BACKUP" "SELECT COUNT(*) FROM pragma_foreign_key_check;")"
[ "$BACKUP_FK_COUNT" = "0" ] ||
    die "Backup foreign-key check failed: $BACKUP_FK_COUNT violation(s)"

sqlite3 "$BACKUP" ".backup '$RESTORED'"
[ -s "$RESTORED" ] || die "Restore target was not created"
sqlite3 "$RESTORED" "PRAGMA integrity_check;" | grep -qx "ok" ||
    die "Restored database integrity failed"
RESTORED_FK_COUNT="$(sqlite3 "$RESTORED" "SELECT COUNT(*) FROM pragma_foreign_key_check;")"
[ "$RESTORED_FK_COUNT" = "0" ] ||
    die "Restored database foreign-key check failed: $RESTORED_FK_COUNT violation(s)"

SOURCE_SCHEMA="$(sqlite3 "$DB" ".schema")"
RESTORED_SCHEMA="$(sqlite3 "$RESTORED" ".schema")"
[ "$SOURCE_SCHEMA" = "$RESTORED_SCHEMA" ] ||
    die "Restored database schema differs from source"

pass "SQLite backup created and integrity verified"
pass "Backup restored to an isolated database"
pass "Restored integrity, foreign keys and schema verified"

db_integrity
artifact_assert_none
finish_gate "WU-14_BACKUP_RESTORE"
