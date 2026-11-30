#!/data/data/com.termux/files/usr/bin/bash
# Canonical A1OS core launcher. Only stops a verified A1OS core process.
set -u
export PATH="/data/data/com.termux/files/usr/bin:$PATH"

SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ROOT="${A1OS_ROOT:-$SCRIPT_ROOT}"
ROOT="$(cd "$ROOT" && pwd -P)" || exit 1
CONFIG="$HOME/.config/a1os/execute.env"
SECRET_HELPER="$ROOT/scripts/control-plane/a1os_secret_env.py"
LOG="$ROOT/logs/a1os-core-launch.log"
PIDFILE="$ROOT/state/a1os-core.pid"
HEALTH="http://127.0.0.1:3011/v1/health"
PORT=3011

mkdir -p "$ROOT/logs" "$ROOT/state"

log() {
    printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >> "$LOG"
}

if [ ! -r "$CONFIG" ]; then
    log "FAIL execution secret file unavailable"
    exit 1
fi

if [ ! -r "$SECRET_HELPER" ] || ! python3 "$SECRET_HELPER" \
    --file "$CONFIG" --key A1OS_EXECUTE_SECRET --check >/dev/null 2>&1; then
    log "FAIL execution secret configuration invalid or insecure"
    exit 1
fi

if [ ! -f "$ROOT/core/api.py" ]; then
    log "FAIL expected API entrypoint missing"
    exit 1
fi

log "=== A1OS CORE LAUNCH ==="

# Inspect actual port owners. Stop only a process whose command and cwd
# both identify it as this A1OS core.
OWNERS="$(ss -lntp 2>/dev/null | grep ":$PORT " | sed -n 's/.*pid=\([0-9][0-9]*\).*/\1/p' | sort -u)"
for pid in $OWNERS; do
    [ -n "$pid" ] || continue
    CMD="$(tr '\000' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
    CWD="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
    case "$CMD" in
        *"uvicorn core.api:app"*)
            if [ "$CWD" != "$ROOT" ]; then
                log "REFUSED port owner $pid has unexpected working directory"
                exit 1
            fi
            log "stopping verified A1OS core pid $pid"
            kill -TERM "$pid" 2>/dev/null || true
            ;;
        *)
            log "REFUSED port $PORT occupied by unverified pid $pid"
            exit 1
            ;;
    esac
done

for i in $(seq 1 15); do
    if ! ss -lnt 2>/dev/null | grep -q ":$PORT "; then
        break
    fi
    sleep 1
done

if ss -lnt 2>/dev/null | grep -q ":$PORT "; then
    log "FAIL port $PORT remains occupied"
    exit 1
fi

# ss may be unavailable in a restricted Termux/PRoot process. Fail closed
# unless the service address can be bound before starting a second core.
if ! python3 "$ROOT/ops/a1os-port-guard.py" \
    --host 127.0.0.1 --port "$PORT" >/dev/null 2>&1; then
    log "REFUSED port $PORT is occupied or availability could not be verified"
    exit 1
fi

cd "$ROOT" || exit 1
nohup python3 "$SECRET_HELPER" --file "$CONFIG" \
    --key A1OS_EXECUTE_SECRET --exec python3 -m uvicorn core.api:app \
    --host 127.0.0.1 --port "$PORT" \
    >> "$ROOT/logs/a1os-production.log" 2>&1 9>&- &
CORE_PID=$!
echo "$CORE_PID" > "$PIDFILE"
log "launched uvicorn core.api:app pid $CORE_PID"

for i in $(seq 1 30); do
    if curl -fsS --max-time 2 "$HEALTH" >/dev/null 2>&1; then
        log "PASS core healthy on 127.0.0.1:$PORT pid $CORE_PID"
        exit 0
    fi
    if ! kill -0 "$CORE_PID" 2>/dev/null; then
        break
    fi
    sleep 1
done

log "FAIL core did not become healthy; pid $CORE_PID"
exit 1
