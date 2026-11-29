#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

GATE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$GATE_DIR/.." && pwd)"
DB="$ROOT/runtime/a1os-platform-api/deployments/a1os-platform/data/a1os-platform.db"
EVIDENCE="$GATE_DIR/evidence"

die() {
    echo "FAIL: $*" >&2
    exit 2
}

pass() {
    echo "PASS: $*"
}

require_cmd() {
    command -v "$1" >/dev/null 2>&1 || die "Required command missing: $1"
}

db_integrity() {
    local result
    result="$(sqlite3 "$DB" 'PRAGMA integrity_check;')"
    [ "$result" = "ok" ] || die "DB integrity failed: $result"
}

fk_integrity() {
    local result
    result="$(sqlite3 "$DB" 'PRAGMA foreign_key_check;')"
    [ -z "$result" ] || die "Foreign-key violations detected: $result"
}

artifact_assert_none() {
    local tenants users audit
    tenants="$(sqlite3 "$DB" "
        SELECT COUNT(*) FROM organizations
        WHERE code LIKE 'TENANT-A-%' OR code LIKE 'TENANT-B-%'
           OR code LIKE 'ATOMIC-%';
    ")"
    users="$(sqlite3 "$DB" "
        SELECT COUNT(*) FROM users WHERE email LIKE '%@a1os.test';
    ")"
    audit="$(sqlite3 "$DB" "
        SELECT COUNT(*) FROM audit_log
        WHERE organization_id IN (
            SELECT id FROM organizations
            WHERE code LIKE 'TENANT-A-%' OR code LIKE 'TENANT-B-%'
               OR code LIKE 'ATOMIC-%'
        )
        OR actor_user_id IN (
            SELECT id FROM users WHERE email LIKE '%@a1os.test'
        );
    ")"
    [ "$tenants" = "0" ] || die "Atomic tenant artifacts remain: $tenants"
    [ "$users" = "0" ] || die "Atomic user artifacts remain: $users"
    [ "$audit" = "0" ] || die "Atomic audit artifacts remain: $audit"
    pass "No atomic artifacts"
}

api_syntax() {
    local api_root="$ROOT/.private/platform/a1os-platform-api/api"
    echo "API SYNTAX"
    python3 -m compileall -q "$api_root" || die "Python API syntax failure"
    pass "Python API syntax"
}

health() {
    local url="$1"
    curl -fsS --max-time 10 "$url" >/dev/null || die "Health check failed: $url"
}

login() {
    local payload token had_xtrace=0
    if [ -z "${A1OS_ADMIN_PASSWORD:-}" ]; then
        local secret_file="${A1OS_ADMIN_PASSWORD_FILE:-$HOME/.a1os/platform-admin-password}"
        [ -r "$secret_file" ] || die "A1OS_ADMIN_PASSWORD is required"
        A1OS_ADMIN_PASSWORD="$(cat "$secret_file")"
        export A1OS_ADMIN_PASSWORD
    fi
    case "$-" in *x*) had_xtrace=1; set +x ;; esac
    payload="$(python3 -c 'import json, os; print(json.dumps({"email":"admin@a1os.io","password":os.environ["A1OS_ADMIN_PASSWORD"]}))')"
    token="$(curl -fsS --max-time 10 -H "Content-Type: application/json" -X POST \
        http://127.0.0.1:3013/v1/auth/login -d "$payload" |
        python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')"
    unset payload
    [ "$had_xtrace" -eq 0 ] || set -x
    [ -n "$token" ] || die "Authentication token missing"
    printf '%s' "$token"
}

start_gate() {
    echo
    echo "============================================================"
    echo " $1 — $2"
    echo "============================================================"
}

finish_gate() {
    echo "============================================================"
    echo "PASS: $1"
    echo "============================================================"
}
