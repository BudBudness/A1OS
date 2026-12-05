#!/usr/bin/env python3
"""Read-only loopback reachability probe for A1OS runtime ports."""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import socket
import urllib.error
import urllib.request


DEFAULT_CONFIG = Path(__file__).with_name("services.json")


def local_services(config: dict) -> list[dict]:
    """Return registered local services; observers have no local listener."""
    services = config.get("services")
    if not isinstance(services, list):
        raise ValueError("services must be a list")
    selected = []
    for service in services:
        if service.get("type") == "observer":
            continue
        port = service.get("port")
        health_url = service.get("health_local")
        if not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError(f"invalid local service port: {service.get('name')}")
        if not isinstance(health_url, str) or not health_url.startswith("http://127.0.0.1:"):
            raise ValueError(f"invalid loopback health URL: {service.get('name')}")
        selected.append(service)
    if not selected or len({service["port"] for service in selected}) != len(selected):
        raise ValueError("local services must be non-empty with unique ports")
    return selected


def load_config(path: Path = DEFAULT_CONFIG) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def probe_tcp(port: int, timeout: float) -> dict:
    """Report loopback TCP reachability without sending application data."""
    try:
        connection = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError as exc:
        return {"status": "unreachable", "error": type(exc).__name__}
    connection.close()
    return {"status": "reachable"}


def probe_http_status(url: str, timeout: float) -> dict:
    """Return only the HTTP status; never read or print the response body."""
    request = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return {"status": "responded", "http_status": response.status}
    except urllib.error.HTTPError as exc:
        exc.close()
        return {"status": "responded", "http_status": exc.code}
    except urllib.error.URLError as exc:
        return {"status": "unreachable", "error": type(exc.reason).__name__}
    except OSError as exc:
        return {"status": "unreachable", "error": type(exc).__name__}


def collect_snapshot(
    timeout: float = 2.0,
    *,
    tcp_probe_fn=None,
    http_probe_fn=None,
    config: dict | None = None,
) -> dict:
    """Collect registry-scoped reachability only; never claim ownership."""
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    tcp_check = tcp_probe_fn or probe_tcp
    http_check = http_probe_fn or probe_http_status
    services = local_services(config if config is not None else load_config())
    ports = {}
    for service in services:
        port = service["port"]
        ports[str(port)] = {
            "tcp": tcp_check(port, timeout),
            "health": http_check(service["health_local"], timeout),
        }
    return {
        "observed_at_utc": datetime.datetime.now(datetime.UTC)
        .isoformat()
        .replace("+00:00", "Z"),
        "scope": "loopback-only",
        "ownership_verified": False,
        "ports": ports,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=2.0)
    args = parser.parse_args()
    try:
        snapshot = collect_snapshot(timeout=args.timeout, config=load_config())
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(snapshot, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
