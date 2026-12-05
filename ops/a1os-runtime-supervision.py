#!/usr/bin/env python3
"""Fail-closed Termux service supervision, process identity and health verifier.

Runit services are tied to their runsv parent and sv status PID. Core is tied
to its guarded launch PID file, matching launch/health log records, procfs
start time, and declared process identity. No process is signaled or changed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.request import Request, urlopen

_IDENTITY_PATH = Path(__file__).with_name("a1os-runtime-identity.py")
_SPEC = importlib.util.spec_from_file_location("a1os_runtime_identity", _IDENTITY_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("runtime_identity_module_unavailable")
_IDENTITY = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_IDENTITY)
inspect_processes = _IDENTITY.inspect_processes
verify_service = _IDENTITY.verify_service

_SOCKET_OWNER_PATH = Path(__file__).with_name("a1os-socket-owner.py")
_SOCKET_SPEC = importlib.util.spec_from_file_location("a1os_socket_owner", _SOCKET_OWNER_PATH)
if _SOCKET_SPEC is None or _SOCKET_SPEC.loader is None:
    raise RuntimeError("socket_owner_module_unavailable")
_SOCKET_OWNER = importlib.util.module_from_spec(_SOCKET_SPEC)
_SOCKET_SPEC.loader.exec_module(_SOCKET_OWNER)
verify_socket_ownership = _SOCKET_OWNER.verify

RUN_STATUS = re.compile(r"^run:\s+([^:]+):\s+\(pid\s+(\d+)\)")
LAUNCH = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ) launched uvicorn core\.api:app pid (\d+)$")
HEALTH = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ PASS core healthy .* pid (\d+)$")


def validate_supervision(service: dict) -> list[str]:
    spec = service.get("supervision")
    if not isinstance(spec, dict):
        return ["supervision_not_declared"]
    kind = spec.get("kind")
    if kind == "runit":
        return [] if isinstance(spec.get("service_name"), str) and spec["service_name"] else ["runit_service_name_missing"]
    if kind == "launcher_pidfile":
        required = ("pidfile", "launch_log")
        return [key + "_missing" for key in required if not isinstance(spec.get(key), str) or not spec[key]]
    return ["unsupported_supervision_kind"]


def parse_runit_status(output: str, service_name: str) -> int | None:
    for line in output.splitlines():
        match = RUN_STATUS.match(line.strip())
        if match and match.group(1) == service_name:
            return int(match.group(2))
    return None


def core_launch_timestamp(log: str, pid: int) -> str | None:
    launched = None
    healthy = False
    for line in log.splitlines():
        match = LAUNCH.match(line.strip())
        if match and int(match.group(2)) == pid:
            launched = match.group(1)
            healthy = False
        match_health = HEALTH.match(line.strip())
        if match_health and int(match_health.group(1)) == pid and launched:
            healthy = True
    return launched if launched and healthy else None


def probe_health(url: str, opener=urlopen) -> dict:
    try:
        request = Request(url, headers={"User-Agent": "A1OS-runtime-supervision/1"})
        with opener(request, timeout=4) as response:
            status = int(response.status)
        return {"status": "healthy" if 200 <= status < 300 else "blocked", "http_status": status}
    except Exception as exc:
        return {"status": "blocked", "reason": type(exc).__name__}


def process_parent(pid: int, proc_root: Path) -> int | None:
    try:
        for line in (proc_root / str(pid) / "status").read_text().splitlines():
            if line.startswith("PPid:"):
                value = line.split(":", 1)[1].strip()
                return int(value)
    except (OSError, ValueError):
        pass
    return None


def process_start_epoch(pid: int, start_ticks: str, proc_root: Path) -> float | None:
    """Estimate wall-clock process start from procfs uptime and kernel start ticks.

    Android builds may omit btime from /proc/stat. /proc/uptime plus the
    process start-time ticks provides the same boot-relative calculation
    without depending on that optional stat field.
    """
    try:
        ticks = int(start_ticks)
        ticks_per_second = int(os.sysconf("SC_CLK_TCK"))
        if ticks < 0 or ticks_per_second <= 0:
            return None
        try:
            # Some Android kernels deny reads of /proc/uptime to app UIDs.
            # CLOCK_BOOTTIME exposes the same boot-relative clock via clock_gettime.
            boot_elapsed = float((proc_root / "uptime").read_text().split()[0])
        except OSError:
            boot_elapsed = time.clock_gettime(time.CLOCK_BOOTTIME)
        if boot_elapsed < 0:
            return None
        return time.time() - boot_elapsed + ticks / ticks_per_second
    except (OSError, ValueError, IndexError, KeyError, AttributeError):
        return None


def verify_runit(service: dict, processes: list[dict], proc_root: Path,
                 runit_root: Path, runner=subprocess.run) -> dict:
    name = service["name"]
    spec = service["supervision"]
    service_name = spec["service_name"]
    service_dir = runit_root / service_name
    run_script = service_dir / "run"
    if not run_script.is_file():
        return {"service": name, "status": "blocked", "reason": "runit_run_script_missing"}
    env = os.environ.copy()
    env["SVDIR"] = str(runit_root)
    try:
        result = runner(["sv", "status", service_name], capture_output=True, text=True,
                        timeout=5, check=False, env=env)
    except Exception as exc:
        return {"service": name, "status": "blocked", "reason": "sv_" + type(exc).__name__}
    child_pid = parse_runit_status(result.stdout or "", service_name)
    identity = verify_service(service, processes)
    if result.returncode != 0 or child_pid is None:
        return {"service": name, "status": "blocked", "reason": "runit_service_not_running",
                "sv_output": (result.stdout or "").strip(), "process_identity": identity}
    if identity.get("status") != "verified" or identity.get("pid") != child_pid:
        return {"service": name, "status": "blocked", "reason": "runit_child_identity_mismatch",
                "runit_child_pid": child_pid, "process_identity": identity}
    parent_pid = process_parent(child_pid, proc_root)
    supervisor = next((p for p in processes if p["pid"] == parent_pid), None)
    if not supervisor or Path(supervisor["argv"][0]).name != "runsv" or service_name not in supervisor["cmdline"]:
        return {"service": name, "status": "blocked", "reason": "runsv_parent_identity_mismatch",
                "child_pid": child_pid, "parent_pid": parent_pid}
    return {"service": name, "status": "verified", "method": "runit-sv-status-plus-runsv-parent",
            "service_name": service_name, "supervisor_pid": parent_pid, "pid": child_pid,
            "process_starttime_ticks": identity["starttime"], "process_identity": identity}


def verify_core(service: dict, processes: list[dict], proc_root: Path, root: Path) -> dict:
    name = service["name"]
    spec = service["supervision"]
    pidfile = root / spec["pidfile"]
    log_file = root / spec["launch_log"]
    try:
        raw_pid = pidfile.read_text(encoding="utf-8").strip()
        if not raw_pid.isdigit() or int(raw_pid) <= 1:
            raise ValueError("invalid_pidfile")
        pid = int(raw_pid)
        log = log_file.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        return {"service": name, "status": "blocked", "reason": "core_launch_evidence_unavailable:" + type(exc).__name__}
    identity = verify_service(service, processes)
    if identity.get("status") != "verified" or identity.get("pid") != pid:
        return {"service": name, "status": "blocked", "reason": "core_pidfile_identity_mismatch",
                "pidfile_pid": pid, "process_identity": identity}
    launched = core_launch_timestamp(log, pid)
    if not launched:
        return {"service": name, "status": "blocked", "reason": "matching_successful_launch_record_missing"}
    start_epoch = process_start_epoch(pid, identity["starttime"], proc_root)
    if start_epoch is None:
        return {"service": name, "status": "blocked", "reason": "procfs_boot_time_unavailable"}
    launch_epoch = dt.datetime.fromisoformat(launched.replace("Z", "+00:00")).timestamp()
    skew = abs(start_epoch - launch_epoch)
    tolerance = int(spec.get("launch_start_tolerance_seconds", 30))
    if skew > tolerance:
        return {"service": name, "status": "blocked", "reason": "pid_reuse_or_stale_launch_record",
                "launch_start_skew_seconds": round(skew, 2), "tolerance_seconds": tolerance}
    return {"service": name, "status": "verified", "method": "guarded-launch-pidfile-log-procfs-starttime",
            "pid": pid, "launch_timestamp": launched, "process_starttime_ticks": identity["starttime"],
            "launch_start_skew_seconds": round(skew, 2), "process_identity": identity}


def verify(config: dict, root: Path, proc_root: Path = Path("/proc"),
           runit_root: Path | None = None, runner=subprocess.run,
           opener=urlopen, socket_verifier=None) -> dict:
    services = config.get("services")
    if not isinstance(services, list) or not services:
        raise ValueError("services must be a non-empty list")
    if runit_root is None:
        prefix = Path(os.environ.get("PREFIX", "/data/data/com.termux/files/usr"))
        runit_root = prefix / "var" / "service"
    processes = inspect_processes(proc_root)
    results = []
    for service in services:
        if service.get("type") == "observer":
            continue
        config_errors = validate_supervision(service)
        if config_errors:
            supervision = {"service": service.get("name"), "status": "blocked",
                           "reason": ",".join(config_errors)}
        elif service["supervision"]["kind"] == "runit":
            supervision = verify_runit(service, processes, proc_root, runit_root, runner)
        else:
            supervision = verify_core(service, processes, proc_root, root)
        health = probe_health(service.get("health_local", ""), opener)
        results.append({"service": service.get("name"), "supervision": supervision, "health": health,
                        "status": "verified" if supervision["status"] == "verified" and health["status"] == "healthy" else "blocked"})
    ownership_check = socket_verifier or verify_socket_ownership
    ownership = ownership_check(config, processes, runner=runner, proc_root=proc_root)
    ownership_by_name = {
        item.get("service"): item
        for item in ownership.get("services", [])
        if isinstance(item, dict)
    }
    ownership_verified = bool(results) and ownership.get("passed") is True
    for result in results:
        item = ownership_by_name.get(result["service"])
        supervision_pid = result.get("supervision", {}).get("pid")
        matches = (
            isinstance(item, dict)
            and item.get("status") == "verified"
            and isinstance(supervision_pid, int)
            and item.get("pid") == supervision_pid
        )
        result["socket_ownership"] = item or {"status": "blocked", "reason": "ownership_evidence_missing"}
        if not matches:
            result["status"] = "blocked"
            ownership_verified = False
    return {"schema": "a1os.runtime-supervision-evidence/v1",
            "observed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
            "method": "runit-parent-chain-or-guarded-launch-record-plus-procfs-starttime-http-health-and-verified-listener-pid",
            "socket_ownership_verified": ownership_verified,
            "socket_ownership": ownership,
            "passed": bool(results) and ownership_verified and all(x["status"] == "verified" for x in results),
            "services": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--config", type=Path)
    parser.add_argument("--proc-root", type=Path, default=Path("/proc"))
    parser.add_argument("--runit-root", type=Path)
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        config_path = args.config or root / "ops" / "services.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        report = verify(config, root, args.proc_root, args.runit_root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"RUNTIME SUPERVISION: BLOCKED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
