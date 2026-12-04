#!/usr/bin/env python3
"""Verify TCP listener ownership using lsof, then bind PID to declared procfs identity.

This is deliberately fail-closed. It does not infer ownership from health checks,
process names alone, or a port's expected configuration.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import importlib.util

_IDENTITY_PATH = Path(__file__).with_name("a1os-runtime-identity.py")
_SPEC = importlib.util.spec_from_file_location("a1os_runtime_identity", _IDENTITY_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("runtime_identity_module_unavailable")
_IDENTITY = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_IDENTITY)
inspect_processes = _IDENTITY.inspect_processes
verify_service = _IDENTITY.verify_service


def listener_pids(port: int, runner=subprocess.run) -> list[int]:
    result = runner(
        ["lsof", "-nP", "-t", f"-iTCP:{port}", "-sTCP:LISTEN"],
        capture_output=True, text=True, timeout=5, check=False,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"lsof_failed_exit_{result.returncode}")
    values = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line:
            if not line.isdigit():
                raise RuntimeError("lsof_returned_invalid_pid")
            values.append(int(line))
    return sorted(set(values))


def verify(config: dict, processes: list[dict], runner=subprocess.run) -> dict:
    results = []
    for service in config.get("services", []):
        if service.get("type") == "observer":
            continue
        port = service.get("port")
        if not isinstance(port, int) or not 1 <= port <= 65535:
            results.append({"service": service.get("name"), "status": "blocked",
                            "reason": "port_not_declared"})
            continue
        try:
            pids = listener_pids(port, runner)
        except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
            results.append({"service": service.get("name"), "port": port,
                            "status": "blocked", "reason": str(exc)})
            continue
        identity = verify_service(service, processes)
        expected_pid = identity.get("pid") if identity.get("status") == "verified" else None
        if len(pids) != 1:
            results.append({"service": service.get("name"), "port": port,
                            "status": "blocked", "reason": "listener_count_not_one",
                            "listener_pids": pids, "process_identity": identity})
        elif expected_pid is None or pids[0] != expected_pid:
            results.append({"service": service.get("name"), "port": port,
                            "status": "blocked", "reason": "listener_pid_identity_mismatch",
                            "listener_pids": pids, "process_identity": identity})
        else:
            results.append({"service": service.get("name"), "port": port,
                            "status": "verified", "pid": pids[0],
                            "process_identity": identity})
    return {
        "schema": "a1os.runtime-socket-ownership/v1",
        "method": "lsof-listener-pid-cross-checked-against-procfs-identity",
        "passed": bool(results) and all(x["status"] == "verified" for x in results),
        "services": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("ops/services.json"))
    parser.add_argument("--proc-root", type=Path, default=Path("/proc"))
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        processes = inspect_processes(args.proc_root)
        report = verify(config, processes)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"RUNTIME SOCKET OWNERSHIP: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
