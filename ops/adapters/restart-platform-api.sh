#!/data/data/com.termux/files/usr/bin/bash
# Adapter: restart the canonical A1OS Platform API (:3013).
set -Eeuo pipefail

export PATH="/data/data/com.termux/files/usr/bin:$PATH"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LAUNCHER="$ROOT/runtime/a1os-platform-api/run-production.sh"
export SVDIR="${SVDIR:-/data/data/com.termux/files/usr/var/service}"

[ -x "$LAUNCHER" ] || {
    echo "ERROR: canonical platform runtime launcher missing or non-executable: $LAUNCHER" >&2
    exit 1
}
command -v sv >/dev/null 2>&1 || {
    echo "ERROR: sv command not available" >&2
    exit 1
}

sv restart a1os-platform-api
for _ in $(seq 1 30); do
    if curl -fsS --max-time 2 "http://127.0.0.1:3013/v1/health" >/dev/null 2>&1; then
        echo "platform-api healthy on :3013"
        exit 0
    fi
    sleep 1
done

echo "ERROR: platform-api failed to become healthy on :3013" >&2
exit 1
