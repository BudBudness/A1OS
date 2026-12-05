#!/usr/bin/env python3
"""A1OS Termux supervisor.

Runs the existing, approval-gated A1OS reconciler on a bounded schedule.
It does not kill processes, rewrite service definitions, alter databases, or
change legacy boot jobs. Recovery remains delegated to the existing guarded
adapters and their protected local approval token.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
RECONCILER = ROOT / "ops" / "a1os-reconciler.py"
STATE_DIR = ROOT / "state"
LOG_DIR = ROOT / "logs"
STATE_FILE = STATE_DIR / "termux-controller-status.json"
LOCK_FILE = ROOT / ".locks" / "termux-controller.lock"
RECONCILE_LOCK = ROOT / ".locks" / "termux-reconcile.lock"
BOOT_DIR = Path.home() / ".termux" / "boot"
BOOT_FILE = BOOT_DIR / "a1os-controller"
DEFAULT_INTERVAL = 300
MAX_BACKOFF = 1800
STOP = False


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def append_log(message: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(LOG_DIR, 0o700)
    with (LOG_DIR / "termux-controller.log").open("a", encoding="utf-8") as stream:
        stream.write(f"{now()} {message.rstrip()}\n")
    os.chmod(LOG_DIR / "termux-controller.log", 0o600)


def resource_snapshot() -> dict:
    snapshot = {"storage": None, "memory": None, "load": None}
    try:
        usage = shutil.disk_usage(ROOT)
        snapshot["storage"] = {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "used_percent": round(usage.used / usage.total * 100, 1) if usage.total else None,
        }
    except OSError:
        pass
    try:
        mem = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, raw = line.split(":", 1)
            parts = raw.strip().split()
            if parts and key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
                mem[key] = int(parts[0]) * 1024
        if mem:
            snapshot["memory"] = mem
    except (OSError, ValueError):
        pass
    try:
        snapshot["load"] = [float(x) for x in Path("/proc/loadavg").read_text().split()[:3]]
    except (OSError, ValueError):
        pass
    return snapshot


def check_environment() -> list[str]:
    errors = []
    if not sys.platform.startswith(("linux", "android")):
        errors.append("expected Linux/Android Termux environment")
    if not RECONCILER.is_file():
        errors.append(f"existing reconciler missing: {RECONCILER}")
    for required in (ROOT / "scripts/control-plane/a1os_root.py",
                     ROOT / "scripts/control-plane/a1os_secret_env.py",
                     ROOT / "ops/services.json"):
        if not required.is_file():
            errors.append(f"required A1OS component missing: {required.relative_to(ROOT)}")
    if not shutil.which("flock"):
        errors.append("flock is unavailable; shell watchdog may still use its own lock")
    return errors


def _run_reconcile_unlocked(timeout: int) -> int:
    errors = check_environment()
    if errors:
        result = {"checked_at": now(), "result": "BLOCKED", "errors": errors,
                  "resources": resource_snapshot()}
        atomic_json(STATE_FILE, result)
        for error in errors:
            append_log("BLOCKED " + error)
        return 2

    env = os.environ.copy()
    env["A1OS_ROOT"] = str(ROOT)
    env.setdefault("A1OS_RECONCILER_APPROVAL_FILE", str(Path.home() / ".config/a1os/reconciler-approval.env"))
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [PYTHON, str(RECONCILER)],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
            close_fds=True,
        )
        output = proc.stdout[-12000:]
        rc = proc.returncode
        outcome = "PASS" if rc == 0 else "FAIL"
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "")
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        output = output[-12000:] + "\ncontroller: reconciler timed out"
        rc, outcome = 124, "TIMEOUT"
    except OSError as exc:
        output = f"controller: reconciler execution failed ({type(exc).__name__})"
        rc, outcome = 127, "ERROR"

    result = {
        "checked_at": now(),
        "result": outcome,
        "exit_code": rc,
        "duration_seconds": round(time.monotonic() - started, 2),
        "reconciler": str(RECONCILER.relative_to(ROOT)),
        "output": output,
        "resources": resource_snapshot(),
        "recovery_policy": "existing-adapters-only; protected-approval-required",
    }
    atomic_json(STATE_FILE, result)
    for line in output.splitlines():
        append_log(line)
    append_log(f"{outcome} reconciler_exit={rc} duration={result['duration_seconds']}s")
    print(f"{outcome}: A1OS reconciliation exit={rc}; evidence={STATE_FILE}")
    return 0 if rc == 0 else 1



def acquire_lock(lock_path: Path = LOCK_FILE):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(lock_path.parent, 0o700)
    handle = lock_path.open("a+")
    os.chmod(lock_path, 0o600)
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def run_reconcile(timeout: int) -> int:
    lock = acquire_lock(RECONCILE_LOCK)
    if lock is None:
        print("BUSY: reconciliation already running; skipped.")
        return 3
    try:
        return _run_reconcile_unlocked(timeout)
    finally:
        lock.close()


def handle_signal(_signum, _frame):
    global STOP
    STOP = True



# A1OS_REPLICATION_SUPERVISION
def run_replication_supervision():
    """Monitor replica health and attempt one bounded local recovery."""
    import subprocess
    from datetime import datetime, timezone

    monitor = ROOT / "ops" / "a1os_replication_monitor.py"
    worker = ROOT / "scripts" / "a1os_replication_worker.py"
    status_file = ROOT / "state" / "replication-supervision-status.json"

    result = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "result": "FAIL",
        "monitor_exit": None,
        "worker_exit": None,
        "recovery_attempted": False,
    }

    try:
        if not monitor.is_file() or not worker.is_file():
            raise FileNotFoundError("Replication monitor or worker missing")

        def run(script, timeout, once=False):
            args = [PYTHON, str(script)]
            if once:
                args.append("--once")
            return subprocess.run(
                args,
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )

        check = run(monitor, 15)
        result["monitor_exit"] = check.returncode
        result["monitor_output"] = check.stdout.strip()

        if check.returncode != 0:
            result["recovery_attempted"] = True
            recovery = run(worker, 90, once=True)
            result["worker_exit"] = recovery.returncode
            result["worker_output"] = recovery.stdout.strip()
            result["worker_error"] = recovery.stderr.strip()

            check = run(monitor, 15)
            result["monitor_exit"] = check.returncode
            result["monitor_output"] = check.stdout.strip()

        if check.returncode == 0:
            result["result"] = "PASS"

        atomic_json(status_file, result)
        append_log(
            "REPLICATION_SUPERVISION "
            + result["result"]
            + " recovery_attempted="
            + str(result["recovery_attempted"])
        )
        return result["result"] == "PASS"

    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        try:
            atomic_json(status_file, result)
            append_log("REPLICATION_SUPERVISION FAIL " + result["error"])
        except Exception:
            pass
        return False

def daemon(interval: int, timeout: int) -> int:
    global STOP
    if interval < 60:
        raise ValueError("interval must be at least 60 seconds")
    lock = acquire_lock()
    if lock is None:
        print("A1OS Termux controller already running; no duplicate started.")
        return 0
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    append_log(f"START pid={os.getpid()} interval={interval}s")
    failures = 0
    try:
        while not STOP:
            run_replication_supervision()
            code = run_reconcile(timeout)
            failures = 0 if code == 0 else min(failures + 1, 6)
            delay = min(interval * (2 ** failures), MAX_BACKOFF) if failures else interval
            append_log(f"NEXT_RUN seconds={delay} failures={failures}")
            deadline = time.monotonic() + delay
            while not STOP and time.monotonic() < deadline:
                time.sleep(min(2, max(0.1, deadline - time.monotonic())))
    finally:
        append_log("STOP")
        lock.close()
    return 0


def install_boot() -> int:
    if BOOT_FILE.exists():
        print(f"REFUSED: {BOOT_FILE} already exists; existing boot configuration preserved.")
        return 2
    BOOT_DIR.mkdir(parents=True, exist_ok=True)
    shell = f"""#!/data/data/com.termux/files/usr/bin/bash
# A1OS_TERMUX_CONTROLLER_MANAGED
set -eu
ROOT={json.dumps(str(ROOT))}
PYTHON={json.dumps(PYTHON)}
mkdir -p "$ROOT/logs"
nohup "$PYTHON" "$ROOT/ops/a1os-termux-controller.py" daemon \\
  >> "$ROOT/logs/termux-controller-boot.log" 2>&1 \\
  </dev/null 9>&- &
"""
    temp = BOOT_FILE.with_suffix(".tmp")
    temp.write_text(shell, encoding="utf-8")
    os.chmod(temp, 0o700)
    os.replace(temp, BOOT_FILE)
    print(f"INSTALLED: {BOOT_FILE}")
    print("Termux:Boot must be installed and Android boot permission enabled for automatic startup.")
    return 0



def show_status() -> int:
    data = {}
    if STATE_FILE.is_file():
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            print("ERROR: controller status file is unreadable.")
            return 2
    else:
        data = {"result": "NOT_RUN", "message": "No reconciliation evidence exists yet."}

    try:
        handle = LOCK_FILE.open("a+")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.seek(0)
            pid = handle.read().strip()
            data["daemon"] = {
                "state": "running",
                "pid": int(pid) if pid.isdigit() else None,
            }
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            data["daemon"] = {"state": "not_running"}
        finally:
            handle.close()
    except OSError as exc:
        data["daemon"] = {"state": "unknown", "error": type(exc).__name__}

    print(json.dumps(data, indent=2))
    return 0 if data.get("result") == "PASS" else 1

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="validate controller prerequisites without changing services")
    sub.add_parser("run", help="run one bounded reconciliation cycle")
    sub.add_parser("status", help="show the latest machine-readable controller result")
    sub.add_parser("install-boot", help="install a dedicated Termux:Boot launcher; preserves existing scripts")
    d = sub.add_parser("daemon", help="run the scheduled autonomous supervisor")
    d.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    d.add_argument("--timeout", type=int, default=180)
    r = sub.add_parser("reconcile", help="run one reconciliation cycle")
    r.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()

    if args.command == "doctor":
        errors = check_environment()
        print(json.dumps({"result": "PASS" if not errors else "BLOCKED",
                          "root": str(ROOT), "python": PYTHON, "errors": errors,
                          "resources": resource_snapshot()}, indent=2))
        return 0 if not errors else 2
    if args.command in {"run", "reconcile"}:
        return run_reconcile(args.timeout)
    if args.command == "status":
        return show_status()
    if args.command == "install-boot":
        return install_boot()
    if args.command == "daemon":
        return daemon(args.interval, args.timeout)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
