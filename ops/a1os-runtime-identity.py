#!/usr/bin/env python3
"""Verify declared A1OS process identity from readable procfs metadata.

This verifies process identity only. It does not claim that a process owns a
TCP listener; loopback reachability and kernel socket ownership are separate
evidence sources.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Callable


class IdentityError(ValueError):
    pass


def _read_process(pid: int, proc_root: Path) -> dict | None:
    root = proc_root / str(pid)
    try:
        raw = (root / "cmdline").read_bytes()
        argv = [part.decode("utf-8", "replace") for part in raw.split(b"\\0") if part]
        if not argv:
            return None
        cwd = os.readlink(root / "cwd")
        exe = os.readlink(root / "exe")
        stat = (root / "stat").read_text(encoding="utf-8")
        tail = stat[stat.rfind(")") + 2 :].split()
        starttime = tail[19]
        return {
            "pid": pid, "argv": argv, "cmdline": " ".join(argv),
            "cwd": os.path.realpath(cwd), "exe": os.path.realpath(exe),
            "starttime": starttime,
        }
    except (OSError, IndexError, ValueError):
        return None


def inspect_processes(proc_root: Path = Path("/proc"),
                      reader: Callable = _read_process) -> list[dict]:
    """Read process metadata without signaling or changing any process."""
    found = []
    try:
        entries = list(proc_root.iterdir())
    except OSError as exc:
        raise IdentityError(f"procfs unavailable: {type(exc).__name__}") from exc
    for entry in entries:
        if entry.name.isdigit():
            item = reader(int(entry.name), proc_root)
            if item is not None:
                found.append(item)
    return found


def verify_service(service: dict, processes: list[dict]) -> dict:
    name = service.get("name", "<unnamed>")
    identity = service.get("process_identity")
    if not isinstance(identity, dict):
        return {"service": name, "status": "blocked",
                "reason": "process_identity_not_declared"}
    required = ("argv_contains",)
    missing = [key for key in required if key not in identity]
    if "executable" not in identity and "executable_names" not in identity:
        missing.append("executable or executable_names")
    if "cwd" not in identity and "cwd_contains" not in identity:
        missing.append("cwd or cwd_contains")
    if missing:
        return {"service": name, "status": "blocked",
                "reason": "identity_contract_incomplete", "missing": missing}
    expected_exe = (
        os.path.realpath(os.path.expanduser(str(identity["executable"])))
        if identity.get("executable") else None
    )
    executable_names = identity.get("executable_names", [])
    expected_cwd = (
        os.path.realpath(os.path.expanduser(str(identity["cwd"])))
        if identity.get("cwd") else None
    )
    cwd_fragments = identity.get("cwd_contains", [])
    fragments = identity["argv_contains"]
    if not isinstance(fragments, list) or not fragments:
        return {"service": name, "status": "blocked",
                "reason": "argv_contains_must_be_nonempty_list"}
    matches = [
        process for process in processes
        if (
            (
                expected_exe is not None
                and (
                    os.path.realpath(process["exe"]) == expected_exe
                    or (
                        process.get("argv")
                        and os.path.realpath(process["argv"][0]) == expected_exe
                    )
                )
            )
            or (
                executable_names
                and (
                    Path(process["exe"]).name in executable_names
                    or (
                        process.get("argv")
                        and Path(process["argv"][0]).name in executable_names
                    )
                )
            )
        )
        and (
            (expected_cwd is not None and process["cwd"] == expected_cwd)
            or (
                cwd_fragments
                and all(fragment in process["cwd"] for fragment in cwd_fragments)
            )
        )
        and all(fragment in process["cmdline"] for fragment in fragments)
    ]
    if len(matches) != 1:
        return {"service": name, "status": "blocked",
                "reason": "process_identity_not_unique", "matches": len(matches)}
    match = matches[0]
    return {
        "service": name, "status": "verified", "pid": match["pid"],
        "starttime": match["starttime"], "executable": match["exe"],
        "cwd": match["cwd"], "argv": match["argv"],
    }


def verify_config(config: dict, processes: list[dict]) -> dict:
    services = config.get("services")
    if not isinstance(services, list) or not services:
        raise IdentityError("services must be a non-empty list")
    managed = [service for service in services if service.get("type") != "observer"]
    skipped = [{"service": service.get("name", "<unnamed>"),
                "status": "skipped", "reason": "external_observer"}
               for service in services if service.get("type") == "observer"]
    results = [verify_service(service, processes) for service in managed]
    return {
        "schema": "a1os.runtime-process-identity/v1",
        "scope": "procfs-process-identity-only",
        "socket_ownership_verified": False,
        "passed": bool(results) and all(item["status"] == "verified" for item in results),
        "services": results + skipped,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("ops/services.json"))
    parser.add_argument("--proc-root", type=Path, default=Path("/proc"))
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        report = verify_config(config, inspect_processes(args.proc_root))
    except (OSError, json.JSONDecodeError, IdentityError) as exc:
        print(f"RUNTIME PROCESS IDENTITY: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
