"""Platform API bootstrap security and database-path regression tests."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "platform" / "a1os-platform-api" / "api" / "app.py"
PACKAGE_NAME = "_a1os_platform_bootstrap_test"
PACKAGE_SPEC = importlib.util.spec_from_file_location(
    PACKAGE_NAME,
    APP_PATH.parent / "__init__.py",
    submodule_search_locations=[str(APP_PATH.parent)],
)
assert PACKAGE_SPEC is not None and PACKAGE_SPEC.loader is not None
PACKAGE = importlib.util.module_from_spec(PACKAGE_SPEC)
sys.modules[PACKAGE_NAME] = PACKAGE
PACKAGE_SPEC.loader.exec_module(PACKAGE)
SPEC = importlib.util.spec_from_file_location(f"{PACKAGE_NAME}.app", APP_PATH)
assert SPEC is not None and SPEC.loader is not None
APP = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = APP
SPEC.loader.exec_module(APP)


def _create_secret(home: Path, *, mode: int = 0o600) -> Path:
    secret_dir = home / ".a1os"
    secret_dir.mkdir(mode=0o700)
    secret = secret_dir / "platform-admin-password"
    secret.write_text("synthetic-bootstrap-password", encoding="utf-8")
    secret.chmod(mode)
    return secret


def test_platform_api_bootstraps_initial_admin_from_protected_secret(tmp_path, monkeypatch):
    _create_secret(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("A1OS_PLATFORM_ADMIN_EMAIL", "admin@example.test")
    database = tmp_path / "bootstrap.db"
    monkeypatch.setattr(APP, "DB_PATH", database)

    APP._init_db()

    connection = sqlite3.connect(database)
    try:
        organization = connection.execute(
            "SELECT code, name, industry FROM organizations"
        ).fetchone()
        admin = connection.execute(
            "SELECT email, role, password_hash FROM users"
        ).fetchone()
    finally:
        connection.close()

    assert organization == ("ICR", "A1OS Control Plane", "platform")
    assert admin[0:2] == ("admin@example.test", "super_admin")
    assert APP._verify_password("synthetic-bootstrap-password", admin[2])


def test_platform_api_rejects_insecure_bootstrap_secret(tmp_path, monkeypatch):
    _create_secret(tmp_path, mode=0o644)
    monkeypatch.setenv("HOME", str(tmp_path))
    database = tmp_path / "unsafe-bootstrap.db"
    monkeypatch.setattr(APP, "DB_PATH", database)

    try:
        APP._init_db()
    except RuntimeError as exc:
        assert "permissions are unsafe" in str(exc)
    else:
        raise AssertionError("insecure bootstrap secret permissions must be rejected")

    connection = sqlite3.connect(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM organizations").fetchone()[0] == 0
    finally:
        connection.close()


def test_platform_readiness_defaults_to_the_configured_database():
    assert APP.A1OS_READINESS_DB == str(APP.DB_PATH)
