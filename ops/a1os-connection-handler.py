#!/usr/bin/env python3
"""Verify that the declared service process accepts a loopback TCP connection.

This is connection-handler evidence only. It does not prove ownership of the
listening socket and must not be used as a substitute for kernel socket tables.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Callable

_IDENTITY_PATH = Path(__file__).with_name("a1os-runtime-identity.py")
_SPEC = importlib.util.spec_from_file_location("a1os_runtime_identity", _IDENTITY_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("runtime_identity_module_unavailable")
_IDENTITY = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_IDENTITY)


def process_socket_fds(pid: int, proc_root: Path = Path("/proc")) -> set[str]:
    """Return socket inode links currently held by a process."""
    found: set[str] = set()
    fd_dir = proc_root / str(pid) / "fd"
    try:
        entries = list(fd_dir.iterdir())
    except OSError:
        return found
    for entry in entries:
        try:
            target = os.readlink(entry)
        except OSError:
            continue
        if target.startswith("socket:[") and target.endswith("]"):
            found.add(target)
    return found


def probe_connection_handler(
    pid: int,
    port: int,
    proc_root: Path = Path("/proc"),
    fd_reader: Callable = process_socket_fds,
    socket_factory: Callable = socket.socket,
    sleeper: Callable = time.sleep,
    attempts: int = 20,
) -> dict:
    """Connect to loopback and look for a newly accepted socket in PID's FDs."""
    before = fd_reader(pid, proc_root)
    client = socket_factory(socket.AF_INET, socket.SOCK_STREAM)
    try:
        client.settimeout(3)
        client.connect(("127.0.0.1", port))
        # Deliberately incomplete headers keep the accepted server-side FD open.
        client.sendall(b"GET / HTTP/1.1\\r\\nHost: localhost\\r\\n")
        for _ in range(attempts):
            sleeper(0.1)
            accepted = fd_reader(pid, proc_root) - before
            if accepted:
                return {
                    "status": "verified",
                    "method": "loopback-accepted-socket-fd-delta",
                    "pid": pid,
                    "port": port,
                    "accepted_socket_fds": sorted(accepted),
                    "scope": "connection-handling-only",
                    "listener_ownership_verified": False,
                }
        return {
            "status": "blocked",
            "reason": "no_process_fd_evidence",
            "pid": pid,
            "port": port,
            "scope": "connection-handling-only",
            "listener_ownership_verified": False,
        }
    except OSError as exc:
        return {
            "status": "blocked",
            "reason": "connection_probe_failed",
            "detail": f"{type(exc).__name__}: {exc}",
            "pid": pid,
            "port": port,
            "scope": "connection-handling-only",
            "listener_ownership_verified": False,
        }
    finally:
        client.close()


def verify(config: dict, processes: list[dict], proc_root: Path = Path("/proc")) -> dict:
    results = []
    for service in config.get("services", []):
        if service.get("type") == "observer":
            continue
        port = service.get("port")
        if not isinstance(port, int) or not 1 <= port <= 65535:
            results.append({
                "service": service.get("name"),
                "status": "blocked",
                "reason": "port_not_declared",
            })
            continue
        identity = _IDENTITY.verify_service(service, processes)
        if identity.get("status") != "verified":
            results.append({
                "service": service.get("name"),
                "status": "blocked",
                "reason": "process_identity_not_verified",
                "process_identity": identity,
            })
            continue
        result = probe_connection_handler(identity["pid"], port, proc_root)
        result["service"] = service.get("name")
        result["process_identity"] = identity
        results.append(result)
    return {
        "schema": "a1os.runtime-connection-handling/v1",
        "scope": "process-accepted-connection-evidence-only",
        "passed": bool(results) and all(item["status"] == "verified" for item in results),
        "listener_ownership_verified": False,
        "services": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("ops/services.json"))
    parser.add_argument("--proc-root", type=Path, default=Path("/proc"))
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        processes = _IDENTITY.inspect_processes(args.proc_root)
        report = verify(config, processes, args.proc_root)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"CONNECTION HANDLING: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
