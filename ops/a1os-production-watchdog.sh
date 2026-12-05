#!/data/data/com.termux/files/usr/bin/bash

set -u
umask 077
export PATH="/data/data/com.termux/files/usr/bin:$PATH"

SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ROOT="${A1OS_ROOT:-$SCRIPT_ROOT}"
ROOT="$(cd "$ROOT" && pwd -P)" || exit 1
export A1OS_ROOT="$ROOT"
LOG="$ROOT/logs/production-watchdog.log"
LOCK="$ROOT/.locks/production-watchdog.lock"
NTFY_TOPIC_FILE="$HOME/.a1os/ntfy.topic"
# Pass only the protected file path to the reconciler. The secret loader validates
# ownership/permissions and the reconciler strips token material from child env.
RECONCILER_APPROVAL_FILE="${A1OS_RECONCILER_APPROVAL_FILE:-$HOME/.config/a1os/reconciler-approval.env}"
export A1OS_RECONCILER_APPROVAL_FILE="$RECONCILER_APPROVAL_FILE"
PLATFORM_DB="${A1OS_PLATFORM_DB:-/data/data/com.termux/files/home/A1OS_RESTORED/runtime/a1os-platform-api/deployments/a1os-platform/data/a1os-platform.db}"
LOGGING_FAILED=0
NOTIFICATION_FAILED=0
FAILURES=0

if ! mkdir -p "$ROOT/logs" "$ROOT/.locks"; then
    printf 'A1OS watchdog: unable to prepare log/lock directories\n' >&2
    exit 1
fi

if ! exec 9>"$LOCK"; then
    printf 'A1OS watchdog: unable to open lock file\n' >&2
    exit 1
fi
flock -n 9 || exit 0

notify() {
    local topic
    if [ ! -r "$NTFY_TOPIC_FILE" ]; then
        printf 'A1OS watchdog: notification topic file unavailable\n' >&2
        NOTIFICATION_FAILED=1
        return 1
    fi
    if ! topic="$(cat "$NTFY_TOPIC_FILE")" || [ -z "$topic" ]; then
        printf 'A1OS watchdog: notification topic file is empty or unreadable\n' >&2
        NOTIFICATION_FAILED=1
        return 1
    fi

    if ! timeout 10s curl -fsS --connect-timeout 3 --max-time 8 \
        -H "Title: A1OS alert" \
        -d "$*" \
        "https://ntfy.sh/$topic" >/dev/null 2>&1; then
        printf 'A1OS watchdog: notification delivery failed\n' >&2
        NOTIFICATION_FAILED=1
        return 1
    fi
}

log() {
    local message="$*"
    if ! printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$message" >> "$LOG"; then
        printf 'A1OS watchdog: unable to write log\n' >&2
        LOGGING_FAILED=1
        return 1
    fi

    case "$message" in
        FAIL*|CRITICAL*) notify "$message" ;;
    esac
}

check_http() {
    local label="$1" url="$2" expected="$3" actual
    actual="$(timeout 10s curl -sS --connect-timeout 3 --max-time 8 \
        -o /dev/null -w '%{http_code}' "$url" 2>/dev/null)" || actual="000"

    if [ "$actual" = "$expected" ]; then
        log "PASS $label http=$actual"
    else
        log "FAIL $label expected=$expected actual=$actual"
        FAILURES=$((FAILURES + 1))
        return 1
    fi
}

echo "A1OS watchdog: local reconciliation and bounded health checks"

RECONCILER="$ROOT/ops/a1os-reconciler.py"
if [ ! -x "$RECONCILER" ]; then
    log "FAIL reconciler missing-or-not-executable"
    FAILURES=$((FAILURES + 1))
else
    output=""
    if output="$(timeout 180s python3 \
        "$RECONCILER" 2>&1)"; then
        while IFS= read -r line; do
            [ -n "$line" ] && log "$line"
        done <<< "$output"
    else
        result=$?
        while IFS= read -r line; do
            [ -n "$line" ] && log "$line"
        done <<< "$output"
        log "FAIL reconciler exit=$result"
        FAILURES=$((FAILURES + 1))
    fi
fi

# Core is independently supervised; monitor health without granting restart authority.
check_http "local-a1os-core-health" "http://127.0.0.1:3011/v1/health" 200 || true
log "INFO service=a1os-core restart-authority=disabled"

check_http "local-little-oaks-static" "http://127.0.0.1:3012/" 200 || true
check_http "local-platform-health" "http://127.0.0.1:3013/v1/health" 200 || true
check_http "local-platform-ready" "http://127.0.0.1:3013/v1/ready" 200 || true
check_http "local-platform-auth-boundary" "http://127.0.0.1:3013/v1/organizations" 401 || true

if sv status cloudflared 2>&1 | grep -q '^run: cloudflared:'; then
    log "PASS cloudflared-runit-supervision"
else
    log "FAIL cloudflared-runit-supervision"
    FAILURES=$((FAILURES + 1))
fi

check_http "public-little-oaks-static" "https://little-oaks.pyongcity.org/" 200 || true
check_http "public-edge-platform-health" "https://edge.pyongcity.org/v1/health" 200 || true
check_http "public-edge-platform-auth-boundary" "https://edge.pyongcity.org/v1/organizations" 401 || true

if [ ! -f "$PLATFORM_DB" ]; then
    log "CRITICAL platform-database-missing"
elif integrity="$(timeout 20s sqlite3 -readonly "$PLATFORM_DB" "PRAGMA integrity_check;" 2>&1)" &&
     [ "$integrity" = "ok" ]; then
    log "PASS platform-database-integrity"
else
    log "CRITICAL platform-database-integrity-failed"
    FAILURES=$((FAILURES + 1))
fi

if [ "$LOGGING_FAILED" -ne 0 ] || [ "$NOTIFICATION_FAILED" -ne 0 ] || [ "$FAILURES" -ne 0 ]; then
    exit 1
fi
