#!/usr/bin/env python3
"""Deterministic validation for the repository engineering contract."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import sys

REQUIRED = (
    "GitHub + Cloudflare + Termux",
    "GOVERN → DISCOVER → SPECIFY → ARCHITECT → PLAN → BUILD → VERIFY → RELEASE → OPERATE → EVOLVE",
    "SCOPE → INSPECT → EXECUTE → PRODUCE → VERIFY → DELIVER → REPORT",
    "explicit approval",
    "Never print, commit or expose secrets",
    "backup/restore",
    "independent verification",
)
FORBIDDEN = (
    re.compile(r"\buse\s+vercel\b", re.IGNORECASE),
    re.compile(r"\buse\s+supabase\b", re.IGNORECASE),
    re.compile(r"\buse\s+convex\b", re.IGNORECASE),
    re.compile(r"\buse\s+firebase\b", re.IGNORECASE),
)


def validate(root: Path) -> list[str]:
    path = root / "ENGINEERING.md"
    if not path.is_file():
        return ["missing canonical engineering contract: ENGINEERING.md"]
    content = path.read_text(encoding="utf-8")
    errors = [f"required policy missing: {phrase}" for phrase in REQUIRED if phrase.casefold() not in content.casefold()]
    for pattern in FORBIDDEN:
        match = pattern.search(content)
        if match:
            errors.append(f"prohibited provider instruction: {match.group(0)}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    errors = validate(root)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        print("A1OS_ENGINEERING_CONTRACT=FAIL", file=sys.stderr)
        return 1
    digest = hashlib.sha256((root / "ENGINEERING.md").read_bytes()).hexdigest()
    print(f"ENGINEERING.md sha256={digest}")
    print("A1OS_ENGINEERING_CONTRACT=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
