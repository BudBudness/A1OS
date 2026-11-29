#!/data/data/com.termux/files/usr/bin/bash
# Restart the services declared in the canonical A1OS service registry.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REGISTRY="$ROOT/ops/services.json"

[ -r "$REGISTRY" ] || {
    echo "ERROR: service registry missing: $REGISTRY" >&2
    exit 1
}

mapfile -t ADAPTERS < <(
    python3 - "$REGISTRY" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    registry = json.load(handle)

services = sorted(
    registry.get("services", []),
    key=lambda service: service.get("boot_order", 999),
)
for service in services:
    if service.get("type") == "observer":
        continue
    for adapter in service.get("adapter", []):
        print(adapter)
PY
)

[ "${#ADAPTERS[@]}" -gt 0 ] || {
    echo "ERROR: no managed service adapters are registered" >&2
    exit 1
}

for adapter in "${ADAPTERS[@]}"; do
    path="$ROOT/$adapter"
    [ -x "$path" ] || {
        echo "ERROR: missing or non-executable service adapter: $path" >&2
        exit 1
    }
    echo "A1OS runtime supervisor: executing $adapter"
    "$path"
done

echo "A1OS runtime supervisor: restart sequence complete"
