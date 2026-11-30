#!/data/data/com.termux/files/usr/bin/bash
# Restart only through the guarded launcher in this checkout.
set -u
export PATH="/data/data/com.termux/files/usr/bin:$PATH"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
exec "$ROOT/ops/a1os-core-launch.sh"
