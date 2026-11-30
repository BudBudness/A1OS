#!/usr/bin/env python3
"""Boot the A1OS Platform API against an isolated temporary database and exercise its contract."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "platform" / "a1os-platform-api"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="a1os-platform-staging-") as temp:
        temp_root = Path(temp)
        home = temp_root / "home"
        secret_dir = home / ".a1os"
        secret_dir.mkdir(parents=True, mode=0o700)
        password = secrets.token_urlsafe(32)
        password_file = secret_dir / "platform-admin-password"
        password_file.write_text(password, encoding="utf-8")
        password_file.chmod(0o600)
        database = temp_root / "staging.sqlite"

        os.environ["HOME"] = str(home)
        os.environ["A1OS_PLATFORM_DB"] = str(database)
        os.environ["A1OS_READINESS_DB"] = str(database)
        os.environ["A1OS_PLATFORM_ADMIN_EMAIL"] = "staging-admin@example.invalid"
        os.environ["A1OS_RUNTIME_ENV"] = "staging"
        os.environ["A1OS_SERVICE_NAME"] = "a1os-platform-api-staging"
        sys.path.insert(0, str(APP_DIR))

        from fastapi.testclient import TestClient
        from api.app import app

        checks: list[str] = []
        with TestClient(app) as client:
            response = client.get("/v1/health")
            assert response.status_code == 200, response.text
            assert response.json()["service"] == "a1os-platform-api"
            checks.append("liveness")

            response = client.get("/v1/ready")
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "ready"
            checks.append("database-readiness")

            response = client.get("/v1/organizations")
            assert response.status_code == 401, response.text
            checks.append("unauthenticated-access-rejected")

            response = client.post(
                "/v1/auth/login",
                json={"email": "staging-admin@example.invalid", "password": password},
            )
            assert response.status_code == 200, response.text
            token = response.json()["token"]
            assert token
            headers = {"Authorization": f"Bearer {token}"}
            checks.append("bootstrap-admin-login")

            response = client.get("/v1/auth/me", headers=headers)
            assert response.status_code == 200, response.text
            assert response.json()["role"] == "super_admin"
            checks.append("authenticated-identity")

            response = client.get("/v1/organizations", headers=headers)
            assert response.status_code == 200, response.text
            assert len(response.json()) == 1
            checks.append("tenant-scoped-organization-read")

            response = client.post(
                "/v1/organizations",
                headers=headers,
                json={"code": "STAGING", "name": "Staging Tenant", "industry": "testing"},
            )
            assert response.status_code == 201, response.text
            created_id = response.json()["organization_id"]
            assert created_id
            checks.append("super-admin-organization-create")

            response = client.get("/v1/organizations", headers=headers)
            assert response.status_code == 200, response.text
            assert len(response.json()) == 2
            checks.append("organization-persistence")

            response = client.post("/v1/auth/logout", headers=headers)
            assert response.status_code == 200, response.text
            response = client.get("/v1/auth/me", headers=headers)
            assert response.status_code == 401, response.text
            checks.append("session-revocation")

        with sqlite3.connect(database) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        checks.append("sqlite-integrity-and-foreign-keys")

        rehearsal = subprocess.run(
            [
                sys.executable,
                str(ROOT / "ops" / "a1os-backup-restore-rehearsal.py"),
                "--root",
                str(ROOT),
                "--db",
                str(database),
                "--backup-dir",
                str(temp_root / "backups"),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        backup_evidence = json.loads(rehearsal.stdout)
        assert backup_evidence["result"] == "PASS"
        assert backup_evidence["rollback_rehearsal"] == "PASS"
        checks.append("isolated-database-backup-restore-rollback")

        print("PASS A1OS platform API isolated staging smoke: " + ", ".join(checks))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
