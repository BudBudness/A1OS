#!/usr/bin/env python3
"""Compare static platform API contracts across two A1OS checkouts.

Reads Python source, SQL schema text, launcher text, and path metadata only.
It does not import application code, open databases, contact services, or prove
behavioral/runtime compatibility.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse


ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "route", "websocket"}


def route_declarations(api_dir: Path) -> list[str]:
    """Return statically decorated method/path pairs from top-level API files."""
    declarations: set[str] = set()
    if not api_dir.is_dir():
        return []
    for source in sorted(api_dir.glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                call = decorator if isinstance(decorator, ast.Call) else None
                target = call.func if call else None
                if not isinstance(target, ast.Attribute) or target.attr.lower() not in ROUTE_METHODS:
                    continue
                if not call.args or not isinstance(call.args[0], ast.Constant):
                    continue
                if isinstance(call.args[0].value, str):
                    declarations.add(f"{target.attr.upper()} {call.args[0].value}")
    return sorted(declarations)


def _database_config(root: Path) -> tuple[str | None, bool]:
    config_path = root / "ops" / "services.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, False
    for service in config.get("services", []):
        health = service.get("health_local")
        if isinstance(health, str) and urlparse(health).port == 3013:
            relative = service.get("database")
            if not isinstance(relative, str):
                return None, False
            path = Path(relative)
            resolved = (root / path).resolve()
            if path.is_absolute() or not resolved.is_relative_to(root.resolve()):
                return relative, False
            return relative, resolved.is_file()
    return None, False


def _checkout_contract(root: Path, other_name: str) -> dict:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"checkout root is not a directory: {root}")
    api_base = root / "platform" / "a1os-platform-api"
    if not api_base.is_dir():
        api_base = root / ".private" / "platform" / "a1os-platform-api"
    api_dir = api_base / "api"
    schema = api_base / "database" / "schema.sql"
    launcher = root / "runtime" / "a1os-platform-api" / "run-production.sh"
    routes = route_declarations(api_dir)
    schema_hash = None
    if schema.is_file():
        schema_hash = hashlib.sha256(schema.read_bytes()).hexdigest()
    try:
        launcher_text = launcher.read_text(encoding="utf-8")
    except OSError:
        launcher_text = ""
    database_relative, database_exists = _database_config(root)
    return {
        "root": str(root),
        "api_source_relative": str(api_dir.relative_to(root)),
        "api_source_exists": api_dir.is_dir(),
        "route_declarations": routes,
        "route_count": len(routes),
        "schema_relative": str(schema.relative_to(root)),
        "schema_sha256": schema_hash,
        "launcher_relative": str(launcher.relative_to(root)),
        "launcher_exists": launcher.is_file(),
        "launcher_references_other_checkout": other_name in launcher_text,
        "database_relative": database_relative,
        "database_file_exists": database_exists,
    }


def compare_checkouts(left_root: str | Path, right_root: str | Path) -> dict:
    left_path = Path(left_root).expanduser().resolve()
    right_path = Path(right_root).expanduser().resolve()
    left = _checkout_contract(left_path, right_path.name)
    right = _checkout_contract(right_path, left_path.name)
    left_routes = set(left["route_declarations"])
    right_routes = set(right["route_declarations"])
    source_match = (
        left["api_source_exists"]
        and right["api_source_exists"]
        and left_routes == right_routes
        and left["schema_sha256"] is not None
        and left["schema_sha256"] == right["schema_sha256"]
    )
    launcher_and_data_match = (
        left["launcher_exists"]
        and right["launcher_exists"]
        and not left["launcher_references_other_checkout"]
        and not right["launcher_references_other_checkout"]
        and left["database_relative"] is not None
        and left["database_relative"] == right["database_relative"]
        and left["database_file_exists"]
        and right["database_file_exists"]
    )
    return {
        "left": left,
        "right": right,
        "route_differences": {
            "left_only": sorted(left_routes - right_routes),
            "right_only": sorted(right_routes - left_routes),
            "shared_count": len(left_routes & right_routes),
        },
        "static_contract_match": bool(source_match and launcher_and_data_match),
        "runtime_compatibility_verified": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--left-root", required=True, type=Path)
    parser.add_argument("--right-root", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = compare_checkouts(args.left_root, args.right_root)
    except (OSError, ValueError, SyntaxError) as exc:
        print(f"static platform comparison failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
