#!/data/data/com.termux/files/usr/bin/bash
# Read-only runtime audit plus a non-destructive SQLite restore rehearsal.
# Does not start/stop services, edit cron, change credentials, or touch production.
set -Eeuo pipefail
export PATH="/data/data/com.termux/files/usr/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SCRIPT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"
ROOT="$(python3 "$SCRIPT_ROOT/scripts/control-plane/a1os_root.py" --root "${A1OS_ROOT:-$SCRIPT_ROOT}" --print-root)"
cd "$ROOT"
PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"

echo "===== A1OS OPERATOR AUDIT ====="
printf 'ROOT=%s\n' "$ROOT"
printf 'GIT_BRANCH=%s\n' "$(git branch --show-current)"
printf 'GIT_HEAD=%s\n' "$(git rev-parse HEAD)"
if [ -n "$(git status --porcelain)" ]; then
  echo "GIT_WORKTREE=DIRTY"
  git status --short
else
  echo "GIT_WORKTREE=CLEAN"
fi

echo "===== LIVE PORT OWNERSHIP (READ ONLY) ====="
if command -v ss >/dev/null 2>&1; then
  for port in 3011 3012 3013 8080; do
    echo "PORT=$port"
    line="$(ss -lntp 2>/dev/null | awk -v p=":$port" '$4 ~ (p"$") {print}')"
    if [ -z "$line" ]; then
      echo "LISTENER=NONE"
      continue
    fi
    printf '%s\n' "$line" | sed -E 's/.*users:\(\("([^"]+)".*/PROCESS=\1/'
    pids="$(printf '%s\n' "$line" | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u || true)"
    for pid in $pids; do
      [ -r "/proc/$pid/cmdline" ] || { echo "PID=$pid DETAILS=UNREADABLE"; continue; }
      cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | sed -E 's/((TOKEN|SECRET|PASSWORD|API_KEY)=)[^ ]+/\1[REDACTED]/Ig; s/(--(token|secret|password|api-key))[ =][^ ]+/\1=[REDACTED]/Ig; s/Bearer [^ ]+/Bearer [REDACTED]/Ig' || true)"
      cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
      printf 'PID=%s CWD=%s CMD=%s\n' "$pid" "$cwd" "$cmd"
    done
  done
else
  echo "PORT_OWNERSHIP=BLOCKED ss-not-installed"
fi

echo "===== RUNTIME PROCESS IDENTITY (PROCFS ONLY) ====="
IDENTITY_REPORT="$HOME/.cache/a1os/runtime-process-identity.json"
mkdir -p "$(dirname "$IDENTITY_REPORT")"
if python3 "$ROOT/ops/a1os-runtime-identity.py" --config "$ROOT/ops/services.json" > "$IDENTITY_REPORT"; then
  cat "$IDENTITY_REPORT"
  echo "PROCESS_IDENTITY=PASS"
else
  result=$?
  cat "$IDENTITY_REPORT" 2>/dev/null || true
  echo "PROCESS_IDENTITY=BLOCKED exit=$result"
fi
echo "===== RUNTIME SOCKET OWNERSHIP (LSOF + PROCFS IDENTITY) ====="
if python3 "$ROOT/ops/a1os-socket-owner.py" --config "$ROOT/ops/services.json"; then
  echo "SOCKET_OWNERSHIP=PASS"
else
  result=$?
  echo "SOCKET_OWNERSHIP=BLOCKED exit=$result"
fi

echo "===== RUNTIME SUPERVISION EVIDENCE ====="
SUPERVISION_REPORT="$HOME/.cache/a1os/runtime-supervision-evidence.json"
mkdir -p "$(dirname "$SUPERVISION_REPORT")"
if python3 "$ROOT/ops/a1os-runtime-supervision.py" --root "$ROOT" --config "$ROOT/ops/services.json" > "$SUPERVISION_REPORT"; then
  cat "$SUPERVISION_REPORT"
  echo "RUNTIME_SUPERVISION=PASS"
else
  result=$?
  cat "$SUPERVISION_REPORT" 2>/dev/null || true
  echo "RUNTIME_SUPERVISION=BLOCKED exit=$result"
fi

echo "===== LOCAL HEALTH SNAPSHOT ====="
python3 "$ROOT/ops/a1os-runtime-probe.py" --timeout 2

echo "===== WATCHDOG SCHEDULING ====="
if command -v crontab >/dev/null 2>&1; then
  cron_matches="$(crontab -l 2>/dev/null | grep -F 'a1os-production-watchdog.sh' || true)"
  if [ -n "$cron_matches" ]; then
    printf '%s\n' "$cron_matches" | sed -E 's/((TOKEN|SECRET|PASSWORD|API_KEY)=)[^ ]+/\1[REDACTED]/Ig; s#https?://[^[:space:]]+#<URL-REDACTED>#g'
  else
    echo "CRON_WATCHDOG=NOT_CONFIGURED"
  fi
else
  echo "CRON_WATCHDOG=UNVERIFIED crontab-not-installed"
fi
for service_dir in "$HOME/.termux/service" "$PREFIX/var/service"; do
  if [ -d "$service_dir" ]; then
    find "$service_dir" -maxdepth 2 -type f -name run -print 2>/dev/null | sed 's#^#RUNIT_SERVICE=#'
  fi
done

echo "===== RECONCILER APPROVAL DELIVERY ====="
APPROVAL_FILE="${A1OS_RECONCILER_APPROVAL_FILE:-$HOME/.config/a1os/reconciler-approval.env}"
if python3 "$ROOT/scripts/control-plane/a1os_secret_env.py" --file "$APPROVAL_FILE" --key A1OS_RECONCILER_APPROVAL_TOKEN --check; then
  echo "RECONCILER_APPROVAL=PASS"
else
  echo "RECONCILER_APPROVAL=BLOCKED"
fi

echo "===== DATABASE BACKUP / RESTORE REHEARSAL ====="
DB="${A1OS_PLATFORM_DB:-$ROOT/runtime/a1os-platform-api/deployments/a1os-platform/data/a1os-platform.db}"
if [ -f "$DB" ]; then
  python3 "$ROOT/ops/a1os-backup-restore-rehearsal.py" --root "$ROOT" --db "$DB"
else
  echo "BACKUP_RESTORE=BLOCKED database-not-found path=$DB"
fi

echo "===== WATCHDOG / RUNIT STATUS ====="
if command -v sv >/dev/null 2>&1; then
  sv status cloudflared 2>&1 || true
else
  echo "RUNIT_STATUS=UNAVAILABLE"
fi

echo "===== END AUDIT ====="
