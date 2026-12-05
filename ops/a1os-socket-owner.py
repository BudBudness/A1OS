#!/usr/bin/env python3
"""Verify TCP listener ownership using lsof, then bind PID to declared procfs identity.

This is deliberately fail-closed. It does not infer ownership from health checks,
process names alone, or a port's expected configuration.
"""
from __future__ import annotations

import argparse
import json
import os
import re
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


def proc_listener_pids(port: int, proc_root: Path = Path("/proc")) -> list[int] | None:
    """Resolve listening socket inodes against process-owned FDs.

    Returns None when procfs does not expose a complete enough view. In that
    case the caller may try lsof; an empty list means the readable scan found
    no listener. This never infers ownership from health or process names.
    """
    try:
        pids = [int(p.name) for p in proc_root.iterdir() if p.name.isdigit()]
    except OSError:
        return None

    owners = []
    scanned = 0
    for pid in pids:
        fd_dir = proc_root / str(pid) / "fd"
        net_dir = proc_root / str(pid) / "net"
        try:
            socket_inodes = set()
            for fd in fd_dir.iterdir():
                try:
                    target = os.readlink(fd)
                except FileNotFoundError:
                    continue
                match = re.fullmatch(r"socket:\[(\d+)\]", target)
                if match:
                    socket_inodes.add(match.group(1))
            tables = []
            for name in ("tcp", "tcp6"):
                table = net_dir / name
                if table.exists():
                    tables.append(table.read_text(encoding="ascii"))
            if not tables:
                continue
            scanned += 1
        except (OSError, PermissionError):
            return None

        for content in tables:
            for line in content.splitlines()[1:]:
                fields = line.split()
                if len(fields) < 10 or fields[3] != "0A":
                    continue
                try:
                    local_port = int(fields[1].rsplit(":", 1)[1], 16)
                except (ValueError, IndexError):
                    continue
                if local_port == port and fields[9] in socket_inodes:
                    owners.append(pid)
    if scanned == 0:
        return None
    return sorted(set(owners))


def verify(config: dict, processes: list[dict], runner=subprocess.run,
           proc_root: Path = Path("/proc")) -> dict:
    results = []
    for service in config.get("services", []):
        if service.get("type") == "observer":
            continue
        port = service.get("port")
        if not isinstance(port, int) or not 1 <= port <= 65535:
            results.append({"service": service.get("name"), "status": "blocked",
                            "reason": "port_not_declared"})
            continue
        pids = proc_listener_pids(port, proc_root)
        ownership_method = "procfs-fd-to-tcp-inode"
        if not pids:
            # Android may expose readable per-process TCP tables while hiding
            # the corresponding socket FD inode mapping. An empty procfs scan
            # is therefore not conclusive; cross-check with lsof before failing.
            try:
                lsof_pids = listener_pids(port, runner)
                if lsof_pids:
                    pids = lsof_pids
                    ownership_method = "lsof-listener-pid-after-empty-procfs-scan"
            except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
                results.append({"service": service.get("name"), "port": port,
                                "status": "blocked", "reason": str(exc),
                                "procfs_listener_pids": pids})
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
                            "status": "verified", "pid": pids[0], "ownership_method": ownership_method,
                            "process_identity": identity})
    return {
        "schema": "a1os.runtime-socket-ownership/v1",
        "method": "procfs-fd-tcp-inode-or-lsof-cross-checked-against-procfs-identity",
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
