#!/usr/bin/env python3
"""Read-only loopback reachability probe for A1OS runtime ports."""
from __future__ import annotations

import argparse
import datetime
import json
import socket
import urllib.error
import urllib.request


PORTS = (3011, 3012, 3013, 8080)
HEALTH_URLS = {
    3011: "http://127.0.0.1:3011/v1/health",
    3013: "http://127.0.0.1:3013/v1/health",
}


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
) -> dict:
    """Collect reachability only; this deliberately does not claim ownership."""
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    tcp_check = tcp_probe_fn or probe_tcp
    http_check = http_probe_fn or probe_http_status
    ports = {}
    for port in PORTS:
        entry = {"tcp": tcp_check(port, timeout)}
        health_url = HEALTH_URLS.get(port)
        if health_url:
            entry["health"] = http_check(health_url, timeout)
        ports[str(port)] = entry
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
        snapshot = collect_snapshot(timeout=args.timeout)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(snapshot, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
