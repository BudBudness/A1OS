#!/data/data/com.termux/files/usr/bin/bash
# Restart the platform API only when the existing :3013 owner is verified.
set -Eeuo pipefail
export PATH="/data/data/com.termux/files/usr/bin:$PATH"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
APP_ROOT="$ROOT/platform/a1os-platform-api"
LAUNCHER="$ROOT/runtime/a1os-platform-api/run-production.sh"
PORT=3013
LOG="$ROOT/logs/platform-api-watchdog.log"

if [ ! -x "$LAUNCHER" ] || [ ! -f "$APP_ROOT/api/app.py" ]; then
    echo "ERROR: platform API launcher/application missing in executing checkout" >&2
    exit 1
fi

OWNERS="$(ss -lntp 2>/dev/null | grep -F ":$PORT " | sed -n 's/.*pid=\([0-9][0-9]*\).*/\1/p' | sort -u)"
for pid in $OWNERS; do
    [ -n "$pid" ] || continue
    [ -r "/proc/$pid/cmdline" ] || {
        echo "ERROR: cannot inspect port owner pid=$pid; refusing restart" >&2
        exit 1
    }
    CMDLINE="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
    CWD="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
    if ! printf '%s' "$CMDLINE" | grep -Fq "uvicorn api.app:app" ||
       ! printf '%s' "$CMDLINE" | grep -Fq -- "--port $PORT" ||
       [ "$CWD" != "$APP_ROOT" ]; then
        echo "ERROR: refusing to stop unverified :$PORT owner pid=$pid" >&2
        exit 1
    fi
    kill -TERM "$pid"
    for _ in $(seq 1 10); do
        if ! kill -0 "$pid" 2>/dev/null; then
            break
        fi
        sleep 1
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "ERROR: verified platform API pid=$pid did not stop cleanly" >&2
        exit 1
    fi
done

if ! python3 "$ROOT/ops/a1os-port-guard.py" --port "$PORT" >/dev/null; then
    echo "ERROR: :$PORT remains occupied; refusing platform API launch" >&2
    exit 1
fi

mkdir -p "$ROOT/logs"
nohup "$LAUNCHER" >> "$LOG" 2>&1 9>&- &
PID=$!
echo "platform-api launcher started pid=$PID"

for _ in $(seq 1 30); do
    if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/v1/health" >/dev/null 2>&1; then
        echo "platform-api healthy on :$PORT"
        exit 0
    fi
    sleep 1
done

kill -TERM "$PID" 2>/dev/null || true
echo "ERROR: platform-api failed to become healthy on :$PORT" >&2
exit 1
