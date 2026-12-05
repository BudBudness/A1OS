#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="${A1OS_ROOT:-$HOME/A1OS}"
HOST="${A1OS_HOST:-127.0.0.1}"
PORT="${A1OS_PORT:-3011}"
URL="http://${HOST}:${PORT}/v1/health"

if ! python3 - "$ROOT" "$PORT" <<'PY'
import os
import sys

expected_root = os.path.realpath(sys.argv[1])
port = sys.argv[2]
found = False

for pid in os.listdir("/proc"):
    if not pid.isdigit():
        continue
    base = f"/proc/{pid}"
    try:
        with open(base + "/cmdline", "rb") as f:
            args = [x.decode(errors="replace") for x in f.read().split(b"\0") if x]
        cwd = os.path.realpath(os.readlink(base + "/cwd"))
    except (OSError, PermissionError):
        continue

    command = " ".join(args)
    owns_core = (
        "uvicorn" in command
        and "core.api:app" in command
        and (f"--port {port}" in command or f"--port={port}" in command)
    )
    if owns_core and cwd == expected_root:
        found = True
        break

if not found:
    print("NO_PROCESS_OWNED_BY_EXPECTED_ROOT")
    sys.exit(1)
PY
then
    exit 1
fi

if ! curl --fail --silent --show-error --max-time 5 "$URL"; then
    echo "FAIL: A1OS Core health endpoint unavailable"
    exit 1
fi

echo
echo "CORE_PROCESS_OWNERSHIP=PASS"
echo "CORE_HEALTH=PASS"
echo "FAILOVER_ACTION=NONE"
