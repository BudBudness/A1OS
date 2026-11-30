#!/usr/bin/env python3
"""Resolve and statically validate an A1OS checkout without runtime side effects."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse


class RootResolutionError(ValueError):
    """Raised when the selected A1OS checkout is missing or ambiguous."""


class ServiceConfigError(ValueError):
    """Raised when service configuration contains unsafe or invalid paths."""


def _checkout_path(path: Path) -> Path:
    candidate = path.expanduser().resolve()
    if not candidate.is_dir():
        raise RootResolutionError(f"A1OS root is not a directory: {candidate}")
    if not (candidate / ".git").exists():
        raise RootResolutionError(f"A1OS root has no Git metadata: {candidate}")
    if not (candidate / "ops" / "services.json").is_file():
        raise RootResolutionError(f"A1OS root has no ops/services.json: {candidate}")
    return candidate


def resolve_root(
    explicit_root: str | Path | None = None,
    *,
    home: str | Path | None = None,
    environ: dict[str, str] | None = None,
) -> Path:
    """Resolve an explicit root, or detect exactly one known checkout under HOME.

    A1OS is the proposed canonical engineering checkout. A1OS_RESTORED remains
    supported for compatibility checks. When neither an argument nor A1OS_ROOT
    selects a checkout, detection succeeds only when exactly one candidate
    directory exists; it never silently picks between both checkouts.
    """
    environment = os.environ if environ is None else environ
    selected = explicit_root if explicit_root is not None else environment.get("A1OS_ROOT")
    if selected is not None:
        if not str(selected).strip():
            raise RootResolutionError("A1OS_ROOT is empty")
        return _checkout_path(Path(selected))

    home_path = Path(home).expanduser() if home is not None else Path.home()
    candidates = [home_path / "A1OS", home_path / "A1OS_RESTORED"]
    existing = [candidate for candidate in candidates if candidate.exists()]
    if not existing:
        raise RootResolutionError(
            "no A1OS checkout found; set A1OS_ROOT to an explicit checkout path"
        )
    if len(existing) != 1:
        names = ", ".join(str(candidate) for candidate in existing)
        raise RootResolutionError(
            f"ambiguous A1OS checkouts ({names}); set A1OS_ROOT explicitly"
        )
    return _checkout_path(existing[0])


def _relative_path(root: Path, value: object, *, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ServiceConfigError(f"{label} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute():
        raise ServiceConfigError(f"{label} must be relative to the A1OS root")
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ServiceConfigError(f"{label} escapes the A1OS root")
    return resolved


def validate_services_config(root: str | Path) -> list[str]:
    """Validate services.json references without probing or starting services."""
    checkout = _checkout_path(Path(root))
    config_path = checkout / "ops" / "services.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ServiceConfigError(f"cannot load ops/services.json: {exc}") from exc

    services = config.get("services") if isinstance(config, dict) else None
    if not isinstance(services, list) or not services:
        raise ServiceConfigError("services must be a non-empty list")

    errors: list[str] = []
    names: set[str] = set()
    ports: dict[int, str] = {}
    for index, service in enumerate(services):
        label = f"services[{index}]"
        if not isinstance(service, dict):
            errors.append(f"{label} must be an object")
            continue
        name = service.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{label}.name must be a non-empty string")
        elif name in names:
            errors.append(f"duplicate service name: {name}")
        else:
            names.add(name)

        health = service.get("health_local")
        if not isinstance(health, str) or not health.strip():
            errors.append(f"{label}.health_local must be a non-empty string")
        elif health != "external":
            parsed = urlparse(health)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                errors.append(f"{label}.health_local must be external or an HTTP(S) URL")
            elif parsed.port is not None:
                previous = ports.get(parsed.port)
                if previous is not None:
                    errors.append(
                        f"duplicate configured health port {parsed.port}: "
                        f"{previous} and {name or label}"
                    )
                else:
                    ports[parsed.port] = str(name or label)

        database = service.get("database")
        if database is not None:
            try:
                _relative_path(checkout, database, label=f"{label}.database")
            except ServiceConfigError as exc:
                errors.append(str(exc))

        adapter = service.get("adapter", [])
        if not isinstance(adapter, list):
            errors.append(f"{label}.adapter must be a list")
            continue
        for adapter_path in adapter:
            try:
                resolved_adapter = _relative_path(
                    checkout, adapter_path, label=f"{label}.adapter"
                )
            except ServiceConfigError as exc:
                errors.append(str(exc))
                continue
            if not resolved_adapter.is_file():
                errors.append(
                    f"{label}.adapter path does not exist: "
                    f"{resolved_adapter.relative_to(checkout)}"
                )

    return errors


def compare_services_configs(left_root: str | Path, right_root: str | Path) -> dict:
    """Compare configured service ownership without claiming runtime ownership."""
    left = _checkout_path(Path(left_root))
    right = _checkout_path(Path(right_root))
    for root in (left, right):
        errors = validate_services_config(root)
        if errors:
            raise ServiceConfigError(
                f"invalid service configuration in {root}: " + "; ".join(errors)
            )

    def inventory(root: Path) -> tuple[dict, dict]:
        config = json.loads((root / "ops" / "services.json").read_text(encoding="utf-8"))
        services = {}
        ports = {}
        for service in config["services"]:
            name = service["name"]
            services[name] = {
                key: service.get(key)
                for key in ("type", "health_local", "database", "adapter", "boot_order")
            }
            health = service.get("health_local")
            if isinstance(health, str):
                port = urlparse(health).port
                if port is not None:
                    ports[str(port)] = name
        return services, ports

    left_services, left_ports = inventory(left)
    right_services, right_ports = inventory(right)
    differences = {}
    for name in sorted(left_services.keys() | right_services.keys()):
        left_entry = left_services.get(name)
        right_entry = right_services.get(name)
        if left_entry != right_entry:
            differences[name] = {"left": left_entry, "right": right_entry}

    configured_ports = {}
    for port in sorted(left_ports.keys() | right_ports.keys(), key=int):
        if left_ports.get(port) != right_ports.get(port):
            configured_ports[port] = {
                "left": left_ports.get(port),
                "right": right_ports.get(port),
            }

    return {
        "left_root": str(left),
        "right_root": str(right),
        "configured_service_differences": differences,
        "configured_port_owner_differences": configured_ports,
        "runtime_ownership_verified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="explicit checkout path (overrides A1OS_ROOT)")
    parser.add_argument(
        "--print-root",
        action="store_true",
        help="print only the resolved path for use by other tools",
    )
    parser.add_argument(
        "--validate-services", action="store_true", help="validate ops/services.json paths"
    )
    parser.add_argument(
        "--compare-services",
        metavar="OTHER_ROOT",
        help="compare configured service maps; does not verify runtime ownership",
    )
    args = parser.parse_args()
    try:
        root = resolve_root(args.root)
        print(root if args.print_root else f"A1OS root: {root}")
        if args.validate_services:
            errors = validate_services_config(root)
            if errors:
                for error in errors:
                    print(f"CONFIG ERROR: {error}")
                return 1
            print("Service configuration: VALID (static path and port checks only)")
        if args.compare_services:
            print(json.dumps(compare_services_configs(root, args.compare_services), indent=2))
    except (RootResolutionError, ServiceConfigError) as exc:
        print(f"A1OS root/configuration: FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
