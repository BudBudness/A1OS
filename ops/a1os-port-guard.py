#!/usr/bin/env python3
"""Fail-closed loopback bindability check for a service port."""
from __future__ import annotations

import argparse
import socket


def port_is_available(host: str, port: int) -> bool:
    """Return whether a temporary bind succeeds; never listen or accept data."""
    if not 1 <= port <= 65535:
        return False
    probe = None
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind((host, port))
    except OSError:
        return False
    finally:
        if probe is not None:
            probe.close()
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    if port_is_available(args.host, args.port):
        print("PORT_AVAILABLE")
        return 0
    print("PORT_UNAVAILABLE")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
