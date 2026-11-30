#!/data/data/com.termux/files/usr/bin/bash

set -euo pipefail
export PATH="/data/data/com.termux/files/usr/bin:$PATH"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
APP_ROOT="$ROOT/platform/a1os-platform-api"
if [ ! -f "$APP_ROOT/api/app.py" ]; then
    echo "ERROR: platform API application is missing from executing checkout: $APP_ROOT" >&2
    exit 1
fi

cd "$APP_ROOT"
exec python3 -m uvicorn api.app:app \
    --host 127.0.0.1 \
    --port 3013 \
    --workers 1 \
    --proxy-headers
