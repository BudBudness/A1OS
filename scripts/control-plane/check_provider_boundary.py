#!/usr/bin/env python3
"""Enforce the Cloudflare + GitHub + Termux engineering-provider boundary.

The guard scans executable source and deployment/configuration files only.
Product code outside canonical-control-plane is intentionally out of scope.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

TEXT_SUFFIXES = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".json", ".toml", ".yaml", ".yml", ".sh", ".env",
    ".tf", ".hcl", ".ini", ".cfg",
}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}
POLICY_NAME = "provider-policy.json"

# Recognized non-approved providers and execution platforms. Patterns target
# SDKs, deployment CLIs, provider hostnames and environment-variable prefixes.
PROVIDER_PATTERNS = {
    "Vercel": re.compile(r"(?i)(?:@vercel/|vercel\.json|VERCEL_|vercel\.app|vercel\.com)"),
    "Supabase": re.compile(r"(?i)(?:@supabase/|supabase\.co|SUPABASE_)"),
    "Convex": re.compile(r"(?i)(?:convex\.dev|convex\.site|CONVEX_|from\s+['\"]convex)"),
    "Firebase": re.compile(r"(?i)(?:firebase-admin|firebase-functions|firebaseapp\.com|FIREBASE_)"),
    "Google OAuth": re.compile(r"(?i)(?:accounts\.google\.com/o/oauth|google-auth-library|GOOGLE_CLIENT_ID|GOOGLE_OAUTH)"),
    "AWS": re.compile(r"(?i)(?:boto3|aws-sdk|AWS_ACCESS_KEY_ID|amazonaws\.com|provider\s*['" ]aws|hashicorp/aws)"),
    "Azure": re.compile(r"(?i)(?:azure-identity|azure-storage|AZURE_CLIENT_ID|\.azurewebsites\.net)"),
    "Netlify": re.compile(r"(?i)(?:netlify\.toml|netlify\.app|NETLIFY_)"),
    "Render": re.compile(r"(?i)(?:render\.com|onrender\.com|RENDER_)"),
    "Railway": re.compile(r"(?i)(?:railway\.app|railway\.json|RAILWAY_)"),
    "Fly.io": re.compile(r"(?i)(?:fly\.io|flyctl|fly\.toml)"),
    "Heroku": re.compile(r"(?i)(?:heroku\.app|heroku-cli|HEROKU_)"),
    "DigitalOcean": re.compile(r"(?i)(?:digitalocean\.com|doctl|DIGITALOCEAN_)"),
    "Neon": re.compile(r"(?i)(?:neon\.tech|@neondatabase/)"),
    "PlanetScale": re.compile(r"(?i)(?:planetscale\.com|@planetscale/)"),
    "MongoDB Atlas": re.compile(r"(?i)(?:mongodb\.net|MONGODB_ATLAS)"),
    "Turso": re.compile(r"(?i)(?:turso\.tech|@libsql/client)"),
}


def load_policy(root: Path) -> dict:
    path = root / "config" / POLICY_NAME
    if not path.is_file():
        raise ValueError(f"required provider policy missing: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    expected = {"cloudflare", "github", "termux"}
    actual = set(data.get("approved_platforms", []))
    if actual != expected:
        raise ValueError(
            f"approved_platforms must be exactly {sorted(expected)}; got {sorted(actual)}"
        )
    return data


def source_files(root: Path) -> list[Path]:
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        files.append(path)
    return sorted(files)


def inspect(root: Path) -> tuple[list[tuple[Path, int, str]], int]:
    violations: list[tuple[Path, int, str]] = []
    files = source_files(root)
    if not files:
        return [(root, 0, "no source/configuration files found; refusing empty scan")], 0

    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError) as exc:
            violations.append((path, 0, f"unreadable file: {type(exc).__name__}"))
            continue
        for number, line in enumerate(lines, 1):
            for provider, pattern in PROVIDER_PATTERNS.items():
                if pattern.search(line):
                    violations.append((path, number, f"unapproved provider reference: {provider}"))
    return violations, len(files)


def self_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "config").mkdir()
        (root / "src").mkdir()
        (root / "config" / POLICY_NAME).write_text(
            json.dumps({"approved_platforms": ["cloudflare", "github", "termux"]}),
            encoding="utf-8",
        )
        (root / "src" / "clean.ts").write_text(
            "export const runtime = 'cloudflare';\\n", encoding="utf-8"
        )
        load_policy(root)
        found, scanned = inspect(root)
        assert scanned == 2 and not found, (scanned, found)

        (root / "src" / "blocked.ts").write_text(
            "import { createClient } from '@supabase/supabase-js';\\n",
            encoding="utf-8",
        )
        found, scanned = inspect(root)
        assert scanned == 3 and any("Supabase" in item[2] for item in found), found

        (root / "src" / "nested").mkdir()
        (root / "src" / "nested" / "blocked.tf").write_text(
            'provider "aws" {}\\n', encoding="utf-8"
        )
        found, scanned = inspect(root)
        assert scanned == 4 and any("AWS" in item[2] for item in found), found
    print("Provider boundary guard self-test: PASS")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("canonical-control-plane"))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    try:
        load_policy(args.root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Provider policy: FAIL: {exc}")
        return 1

    violations, scanned = inspect(args.root)
    print(f"Scanned {scanned} canonical source/configuration file(s).")
    if violations:
        for path, line, reason in violations:
            print(f"ERROR: {path}:{line}: {reason}")
        print("Provider boundary check: FAIL")
        return 1
    print("Provider boundary check: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
