#!/usr/bin/env python3
"""Verify TCP listener ownership using lsof, then bind PID to declared procfs identity.

This is deliberately fail-closed. It does not infer ownership from health checks,
process names alone, or a port's expected configuration.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import socket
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



def ss_listener_pids(port: int, runner=subprocess.run) -> list[int] | None:
    """Resolve listener PIDs from Linux inet_diag via ss.

    None means ss is unavailable, denied, or did not expose process ownership.
    An empty list means ss completed and showed no LISTEN socket on the port.
    """
    try:
        result = runner(
            ["ss", "-H", "-ltnp"], capture_output=True, text=True,
            timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not (result.stdout or "").strip():
        return None
    owners: list[int] = []
    matched_listener_without_pid = False
    for line in (result.stdout or "").splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[0].upper() != "LISTEN":
            continue
        endpoint = fields[3]
        try:
            local_port = int(endpoint.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            continue
        if local_port != port:
            continue
        pids = [int(value) for value in re.findall(r"pid=(\d+)", line)]
        if pids:
            owners.extend(pids)
        else:
            matched_listener_without_pid = True
    if matched_listener_without_pid:
        return None
    return sorted(set(owners))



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



def duplicate_process_fd(pid: int, target_fd: int) -> int:
    """Duplicate a target process FD using raw pidfd_open/pidfd_getfd syscalls.

    Android Python builds may omit os.pidfd_open even when the kernel implements
    the syscall. Linux assigns stable generic syscall numbers 434 and 438.
    """
    libc = ctypes.CDLL(None, use_errno=True)
    syscall = libc.syscall
    syscall.restype = ctypes.c_long

    pidfd = syscall(ctypes.c_long(434), ctypes.c_int(pid), ctypes.c_uint(0))
    if pidfd < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))

    try:
        result = syscall(ctypes.c_long(438), ctypes.c_int(pidfd),
                         ctypes.c_int(target_fd), ctypes.c_uint(0))
        if result < 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        return int(result)
    finally:
        os.close(int(pidfd))


def pidfd_listener_fds(pid: int, port: int, proc_root: Path = Path("/proc"),
                       duplicator=duplicate_process_fd, evidence: dict | None = None) -> list[int] | None:
    """Inspect target-process socket FDs and retain precise access diagnostics."""
    evidence = evidence if evidence is not None else {}
    fd_dir = proc_root / str(pid) / "fd"
    try:
        entries = list(fd_dir.iterdir())
    except OSError as exc:
        evidence.update(status="unavailable", reason="process_fd_directory_unreadable",
                        detail=f"{type(exc).__name__}: {exc}")
        return None
    listeners: list[int] = []
    inspected = 0
    candidates = 0
    for entry in entries:
        try:
            target = os.readlink(entry)
        except FileNotFoundError:
            continue
        except OSError as exc:
            evidence.update(status="unavailable", reason="process_fd_link_unreadable",
                            detail=f"{type(exc).__name__}: {exc}")
            return None
        if not re.fullmatch(r"socket:\[\d+\]", target):
            continue
        candidates += 1
        try:
            remote_fd = duplicator(pid, int(entry.name))
        except OSError as exc:
            evidence.update(status="unavailable", reason="pidfd_getfd_denied_or_unsupported",
                            errno=exc.errno, detail=f"{type(exc).__name__}: {exc}",
                            socket_fd_candidates=candidates)
            return None
        try:
            sock = socket.socket(fileno=remote_fd)
            try:
                inspected += 1
                accepting = sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
                local = sock.getsockname()
                if accepting == 1 and len(local) >= 2 and int(local[1]) == port:
                    listeners.append(int(entry.name))
            finally:
                sock.close()
        except OSError as exc:
            evidence.update(status="unavailable", reason="duplicated_socket_inspection_failed",
                            detail=f"{type(exc).__name__}: {exc}",
                            socket_fd_candidates=candidates, inspected_socket_fds=inspected)
            return None
    evidence.update(
        status="listener_found" if listeners else ("no_listener_on_expected_port" if inspected else "unavailable"),
        socket_fd_candidates=candidates,
        inspected_socket_fds=inspected,
        listener_fds=sorted(listeners),
    )
    if inspected == 0:
        evidence.setdefault("reason", "no_readable_socket_fds")
        return None
    return sorted(listeners)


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
        identity = verify_service(service, processes)
        expected_pid = identity.get("pid") if identity.get("status") == "verified" else None
        pids = proc_listener_pids(port, proc_root)
        evidence = {"procfs": {"status": "unavailable" if pids is None else ("listener_found" if pids else "no_listener_found"),
                                "listener_pids": pids}}
        ownership_method = "procfs-fd-to-tcp-inode"
        pidfd_evidence = {}
        if (not pids) and expected_pid is not None:
            # Inspect the declared process's actual socket descriptors. Preserve
            # the kernel error so Android permission restrictions are diagnosable.
            listener_fds = pidfd_listener_fds(expected_pid, port, proc_root, evidence=pidfd_evidence)
            if listener_fds:
                pids = [expected_pid]
                ownership_method = "pidfd-getfd-so-acceptconn"
        evidence["pidfd_getfd"] = pidfd_evidence or {"status": "not_attempted", "reason": "process_identity_unverified"}
        ss_pids = None
        if not pids:
            ss_pids = ss_listener_pids(port, runner)
            evidence["ss_inet_diag"] = {"status": "unavailable_or_process_metadata_hidden" if ss_pids is None else ("listener_found" if ss_pids else "no_listener_visible"),
                                        "listener_pids": ss_pids}
            if ss_pids:
                pids = ss_pids
                ownership_method = "ss-inet-diag-listener-pid"
        if not pids and ("com.termux" in os.environ.get("PREFIX", "") or os.environ.get("TERMUX_VERSION")):
            results.append({"service": service.get("name"), "port": port,
                            "status": "blocked",
                            "reason": "android_socket_ownership_not_observable",
                            "listener_pids": [], "process_identity": identity,
                            "ownership_evidence": evidence})
            continue
        if not pids:
            try:
                lsof_pids = listener_pids(port, runner)
                evidence["lsof"] = {"status": "listener_found" if lsof_pids else "no_listener_visible",
                                    "listener_pids": lsof_pids}
                pids = lsof_pids
                if lsof_pids:
                    ownership_method = "lsof-listener-pid"
            except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
                evidence["lsof"] = {"status": "unavailable", "detail": f"{type(exc).__name__}: {exc}"}
        pids = pids or []
        if len(pids) != 1:
            results.append({"service": service.get("name"), "port": port,
                            "status": "blocked", "reason": "listener_count_not_one",
                            "listener_pids": pids, "process_identity": identity,
                            "ownership_evidence": evidence})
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
        "method": "procfs-fd-tcp-inode-or-pidfd-getfd-or-ss-inet-diag-or-lsof-cross-checked-against-procfs-identity",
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
