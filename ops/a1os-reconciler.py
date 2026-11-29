#!/data/data/com.termux/files/usr/bin/python3
"""Reconcile A1OS services against the repository's desired service registry."""
from __future__ import annotations

import asyncio
import datetime
import json
import os
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_ROOT = ROOT / ".private"
if str(PRIVATE_ROOT) not in sys.path:
    sys.path.insert(0, str(PRIVATE_ROOT))

REGISTRY = ROOT / "ops/services.json"
STATUS_FILE = ROOT / "state/reconciler-status.json"
LOG_FILE = ROOT / "logs/reconciler.log"

PROBE_TIMEOUT = 5
ADAPTER_TIMEOUT = 120
MAX_RETRIES = 3


def log(message: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with LOG_FILE.open("a", encoding="utf-8") as handle:
        handle.write(f"{timestamp} {message}\n")


def probe(url: str) -> int | None:
    try:
        request = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT) as response:
            return response.status
    except Exception:
        return None


def run_adapter(service: dict) -> str:
    adapter = service.get("adapter", [])
    if service.get("type") == "observer":
        return "observer-only"
    if not adapter:
        return "no-adapter"

    token = os.environ.get("A1OS_RECONCILER_APPROVAL_TOKEN")
    if not token:
        return "adapter-blocked"

    from core.execution.v2.security.sandbox import Sandbox

    try:
        result = asyncio.run(
            Sandbox().execute(
                adapter,
                approval_token=token,
                request_id=f"reconciler-{service.get('name', 'unknown')}",
                payload={
                    "service": service.get("name"),
                    "timeout_seconds": ADAPTER_TIMEOUT,
                },
            )
        )
    except TimeoutError:
        return "adapter-timeout"
    except Exception as exc:
        log(f"adapter execution failed for {service.get('name')}: {type(exc).__name__}")
        return "adapter-failed"

    if result.state.value != "completed":
        error = result.error or ""
        if "human_approval_required" in error or "authorization_failed" in error:
            return "adapter-blocked"
        if "adapter-timeout" in error or "TimeoutError" in error:
            return "adapter-timeout"
        return "adapter-failed"

    execution = result.result
    if isinstance(execution, dict) and execution.get("returncode") == 0:
        return "adapter-ok"
    return "adapter-failed"


def external_status(observer_url: str | None) -> dict:
    if not observer_url:
        return {}
    try:
        request = urllib.request.Request(
            observer_url, headers={"Accept": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8"))
        return {
            service["name"]: service["status"]
            for service in data.get("services", [])
            if "name" in service and "status" in service
        }
    except Exception as exc:
        log(f"external observer unavailable: {type(exc).__name__}")
        return {}


def main() -> int:
    (ROOT / "state").mkdir(parents=True, exist_ok=True)
    (ROOT / "logs").mkdir(parents=True, exist_ok=True)

    with REGISTRY.open(encoding="utf-8") as handle:
        registry = json.load(handle)
    services = sorted(
        registry["services"], key=lambda service: service.get("boot_order", 999)
    )
    external = external_status(registry.get("external_observer"))

    results = []
    failed = False
    for service in services:
        name = service["name"]
        if service.get("type") == "observer":
            results.append({"name": name, "status": "observer"})
            print(f"PASS service={name} observer-only", flush=True)
            continue

        url = service["health_local"]
        status = probe(url)
        if status is not None:
            entry = {"name": name, "status": "ok", "http": status}
            if external.get(name) == "down":
                entry["external"] = "down"
                print(f"WARN service={name} external=down (local ok)", flush=True)
            else:
                print(f"PASS service={name}", flush=True)
            results.append(entry)
            continue

        adapter_result = run_adapter(service)
        recovered_status = None
        if adapter_result == "adapter-ok":
            for _ in range(MAX_RETRIES):
                recovered_status = probe(url)
                if recovered_status is not None:
                    break
                time.sleep(3)

        if recovered_status is not None:
            results.append({
                "name": name, "status": "recovered", "http": recovered_status
            })
            print(f"RECOVERED service={name} adapter=ok", flush=True)
        else:
            failed = True
            results.append({
                "name": name, "status": "down", "adapter": adapter_result
            })
            print(
                f"FAIL service={name} recovery-failed adapter={adapter_result}",
                flush=True,
            )

    summary = {
        "generated_at": datetime.datetime.now(datetime.UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "overall": "down" if failed else "ok",
        "services": results,
    }
    with STATUS_FILE.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
