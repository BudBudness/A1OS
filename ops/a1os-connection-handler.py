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
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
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



def verify_supervision(service: dict, expected_pid: int, root: Path,
                      runner: Callable = subprocess.run,
                      which: Callable = shutil.which) -> dict:
    """Match the process-identity PID to its declared local supervisor record."""
    name = service.get("name", "<unnamed>")
    contract = service.get("supervision")
    if not isinstance(contract, dict):
        return {"service": name, "status": "blocked",
                "reason": "supervision_not_declared"}

    kind = contract.get("kind")
    if kind == "launcher_pidfile":
        relative = contract.get("pidfile")
        if not isinstance(relative, str) or not relative:
            return {"service": name, "status": "blocked",
                    "reason": "supervision_pidfile_not_declared"}
        path = (root / relative).resolve()
        try:
            raw = path.read_text(encoding="ascii").strip()
        except OSError as exc:
            return {"service": name, "status": "blocked",
                    "reason": "supervision_pidfile_unreadable",
                    "detail": type(exc).__name__}
        if not raw.isdigit():
            return {"service": name, "status": "blocked",
                    "reason": "supervision_pidfile_invalid"}
        observed = int(raw)
        if observed != expected_pid:
            return {"service": name, "status": "blocked",
                    "reason": "supervisor_pid_mismatch",
                    "expected_pid": expected_pid, "observed_pid": observed}
        return {"service": name, "status": "verified", "kind": kind,
                "pid": observed, "source": str(path)}

    if kind == "runit":
        service_name = contract.get("service_name")
        if not isinstance(service_name, str) or not service_name:
            return {"service": name, "status": "blocked",
                    "reason": "runit_service_name_not_declared"}
        sv = which("sv")
        if not sv:
            return {"service": name, "status": "blocked",
                    "reason": "runit_sv_unavailable"}
        try:
            result = runner([sv, "status", service_name], capture_output=True,
                            text=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"service": name, "status": "blocked",
                    "reason": "runit_status_unavailable",
                    "detail": type(exc).__name__}
        output = (result.stdout or "").strip()
        match = re.match(
            r"^run:\s*" + re.escape(service_name) + r":\s*\(pid\s+(\d+)\)",
            output,
        )
        if result.returncode != 0 or not match:
            return {"service": name, "status": "blocked",
                    "reason": "runit_service_not_running",
                    "status_output": output[:300]}
        observed = int(match.group(1))
        if observed != expected_pid:
            return {"service": name, "status": "blocked",
                    "reason": "supervisor_pid_mismatch",
                    "expected_pid": expected_pid, "observed_pid": observed}
        return {"service": name, "status": "verified", "kind": kind,
                "service_name": service_name, "pid": observed,
                "source": "sv status"}

    return {"service": name, "status": "blocked",
            "reason": "unsupported_supervision_kind", "kind": kind}



def probe_health(url: str, timeout: float = 3.0) -> dict:
    """Check a declared loopback HTTP health endpoint without following redirects."""
    from urllib.parse import urlsplit
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"}:
        return {"status": "blocked", "reason": "health_url_not_loopback_http",
                "url": url}
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        opener = urllib.request.build_opener(
            urllib.request.HTTPHandler(),
            urllib.request.HTTPSHandler(),
        )
        with opener.open(request, timeout=timeout) as response:
            code = response.status
            return {"status": "verified" if 200 <= code < 300 else "blocked",
                    "http_status": code, "url": url}
    except urllib.error.HTTPError as exc:
        return {"status": "blocked", "http_status": exc.code, "url": url,
                "reason": "health_http_error"}
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        return {"status": "blocked", "url": url,
                "reason": "health_probe_failed",
                "detail": f"{type(exc).__name__}: {exc}"}


def verify(config: dict, processes: list[dict], proc_root: Path = Path("/proc"), root: Path = Path.cwd()) -> dict:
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
        supervision = verify_supervision(service, identity["pid"], root)
        if supervision.get("status") != "verified":
            results.append({
                "service": service.get("name"),
                "status": "blocked",
                "reason": "supervisor_process_not_verified",
                "process_identity": identity,
                "supervision": supervision,
                "scope": "supervisor-to-process-contract-only",
                "listener_ownership_verified": False,
            })
            continue
        health_url = service.get("health_local")
        health = probe_health(health_url) if isinstance(health_url, str) else {
            "status": "blocked", "reason": "health_endpoint_not_declared"
        }
        if health.get("status") != "verified":
            results.append({
                "service": service.get("name"), "status": "blocked",
                "reason": "health_check_failed", "process_identity": identity,
                "supervision": supervision, "health": health,
                "scope": "supervised-runtime-health-only",
                "listener_ownership_verified": False,
            })
            continue
        result = probe_connection_handler(identity["pid"], port, proc_root)
        result["service"] = service.get("name")
        result["process_identity"] = identity
        result["supervision"] = supervision
        result["health"] = health
        result["scope"] = "supervised-process-health-and-accepted-connection"
        results.append(result)
    return {
        "schema": "a1os.runtime-acceptance/v1",
        "scope": "process-identity+supervisor+loopback-health+accepted-connection",
        "passed": bool(results) and all(item["status"] == "verified" for item in results),
        "checks": ["process_identity", "supervisor_pid", "loopback_health", "accepted_connection_fd"],
        "listener_ownership_verified": False,
        "services": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("ops/services.json"))
    parser.add_argument("--proc-root", type=Path, default=Path("/proc"))
    parser.add_argument("--root", type=Path, default=Path.cwd(),
                        help="A1OS checkout root for relative supervisor state paths")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        processes = _IDENTITY.inspect_processes(args.proc_root)
        report = verify(config, processes, args.proc_root, args.root)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"CONNECTION HANDLING: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
