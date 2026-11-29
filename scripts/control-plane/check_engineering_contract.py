#!/usr/bin/env python3
"""Deterministic validation and preflight for A1OS engineering contracts."""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT_CONTRACT = "ENGINEERING.md"
SCOPED_CONTRACTS = {"canonical-control-plane": "canonical-control-plane/ENGINEERING.md"}
REQUIRED_ROOT = (
    "GitHub", "Cloudflare", "Termux", "explicit approval",
    "Never print, commit or expose secrets", "Preserve unrelated work",
)
FORBIDDEN = (
    re.compile(r"\buse\s+vercel\b", re.I),
    re.compile(r"\buse\s+supabase\b", re.I),
    re.compile(r"\buse\s+convex\b", re.I),
    re.compile(r"\buse\s+firebase\b", re.I),
)


def validate(root: Path) -> list[str]:
    errors: list[str] = []
    paths = [ROOT_CONTRACT, *SCOPED_CONTRACTS.values()]
    for rel in paths:
        path = root / rel
        if not path.is_file():
            errors.append(f"missing engineering contract: {rel}")
            continue
        content = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            match = pattern.search(content)
            if match:
                errors.append(f"{rel}: prohibited provider instruction: {match.group(0)}")
    root_path = root / ROOT_CONTRACT
    if root_path.is_file():
        content = root_path.read_text(encoding="utf-8")
        for phrase in REQUIRED_ROOT:
            if phrase.casefold() not in content.casefold():
                errors.append(f"{ROOT_CONTRACT}: required policy missing: {phrase}")
    return errors


def applicable(root: Path, target: str) -> list[Path]:
    target_path = Path(target)
    chain = [root / ROOT_CONTRACT]
    for directory, rel in SCOPED_CONTRACTS.items():
        if target_path.parts and target_path.parts[0] == directory:
            chain.append(root / rel)
    return chain


def preflight(root: Path, target: str) -> int:
    errors = validate(root)
    if errors:
        for error in errors:
            print(f"ENGINEERING PREFLIGHT BLOCKED: {error}", file=sys.stderr)
        print("A1OS_ENGINEERING_PREFLIGHT=FAIL", file=sys.stderr)
        return 1
    print(f"A1OS_ENGINEERING_PREFLIGHT target={target}")
    for path in applicable(root, target):
        content = path.read_text(encoding="utf-8")
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        print(f"\n===== {path.relative_to(root)} sha256={digest} =====")
        print(content.rstrip())
    print("\nA1OS_ENGINEERING_PREFLIGHT=PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--for-path", default=".")
    args = parser.parse_args()
    root = args.root.resolve()
    errors = validate(root)
    if args.preflight:
        return preflight(root, args.for_path)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print("A1OS_ENGINEERING_CONTRACT=FAIL")
        return 1
    print("A1OS_ENGINEERING_CONTRACT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
