#!/data/data/com.termux/files/usr/bin/bash
# Canonical A1OS core restart adapter.
set -u
export PATH="/data/data/com.termux/files/usr/bin:$PATH"
exec "$HOME/A1OS/ops/a1os-core-launch.sh"
