"""Tests for value-safe A1OS secret loading and fail-closed execution."""

import importlib.util
import json
import os
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SECRET_HELPER_PATH = ROOT / "scripts" / "control-plane" / "a1os_secret_env.py"


def load_module(name: str, path: Path):
    loader = SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


secret_env = load_module("a1os_secret_env_under_test", SECRET_HELPER_PATH)


def make_secret_file(tmp_path: Path, text: str, *, mode: int = 0o600) -> Path:
    directory = tmp_path / "a1os-secret"
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    path = directory / "execute.env"
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


@pytest.mark.parametrize(
    ("assignment", "expected"),
    [
        ("export A1OS_EXECUTE_SECRET=test-only-secret_123+/=", "test-only-secret_123+/="),
        ("A1OS_EXECUTE_SECRET='test-only-secret'", "test-only-secret"),
        ('export A1OS_EXECUTE_SECRET="test-only-secret"', "test-only-secret"),
    ],
)
def test_loader_accepts_safe_assignment_forms(tmp_path, assignment, expected):
    path = make_secret_file(tmp_path, assignment + "\n")

    assert secret_env.load_secret_file(path, "A1OS_EXECUTE_SECRET") == expected


@pytest.mark.parametrize(
    "contents",
    [
        "",
        "export A1OS_EXECUTE_SECRET=\n",
        "export A1OS_EXECUTE_SECRET=first\nexport A1OS_EXECUTE_SECRET=second\n",
        'export A1OS_EXECUTE_SECRET="$(touch /tmp/not-run)"\n',
        "A1OS_EXECUTE_SECRET=value\nOTHER_SETTING=value\n",
    ],
)
def test_loader_rejects_missing_duplicate_or_shell_syntax(tmp_path, contents):
    path = make_secret_file(tmp_path, contents)

    with pytest.raises(secret_env.SecretConfigError):
        secret_env.load_secret_file(path, "A1OS_EXECUTE_SECRET")


def test_loader_rejects_group_or_world_access_without_changing_permissions(tmp_path):
    path = make_secret_file(tmp_path, "A1OS_EXECUTE_SECRET=test-only-secret\n", mode=0o640)

    with pytest.raises(secret_env.SecretConfigError, match="permissions"):
        secret_env.load_secret_file(path, "A1OS_EXECUTE_SECRET")
    assert path.stat().st_mode & 0o777 == 0o640


def test_loader_rejects_symlink_secret_path(tmp_path):
    actual = make_secret_file(tmp_path, "A1OS_EXECUTE_SECRET=test-only-secret\n")
    link = actual.parent / "linked.env"
    link.symlink_to(actual)

    with pytest.raises(secret_env.SecretConfigError, match="non-symlink"):
        secret_env.load_secret_file(link, "A1OS_EXECUTE_SECRET")


def test_loader_rejects_group_or_world_access_on_parent_directory(tmp_path):
    path = make_secret_file(tmp_path, "A1OS_EXECUTE_SECRET=test-only-secret\n")
    path.parent.chmod(0o750)

    with pytest.raises(secret_env.SecretConfigError, match="directory permissions"):
        secret_env.load_secret_file(path, "A1OS_EXECUTE_SECRET")


def test_loader_rejects_non_allowlisted_secret_key(tmp_path):
    path = make_secret_file(tmp_path, "UNAPPROVED=value\n")

    with pytest.raises(secret_env.SecretConfigError, match="not allow-listed"):
        secret_env.load_secret_file(path, "UNAPPROVED")


def test_exec_mode_injects_secret_without_printing_it(tmp_path):
    path = make_secret_file(tmp_path, "A1OS_EXECUTE_SECRET=test-only-secret\n")
    child = (
        "import os; raise SystemExit(0 if "
        "os.environ.get('A1OS_EXECUTE_SECRET', '').startswith('test-only-') else 1)"
    )
    result = subprocess.run(
        [
            sys.executable,
            str(SECRET_HELPER_PATH),
            "--file",
            str(path),
            "--key",
            "A1OS_EXECUTE_SECRET",
            "--exec",
            sys.executable,
            "-c",
            child,
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert "test-only-secret" not in result.stderr


def test_a1ctl_uses_the_shared_secret_loader(tmp_path, monkeypatch):
    path = make_secret_file(tmp_path, "export A1OS_EXECUTE_SECRET=test-only-secret\n")
    module = load_module("a1ctl_under_test", ROOT / "a1ctl")
    monkeypatch.setattr(module, "SECRET_FILE", path)

    assert module.load_secret() == "test-only-secret"


def test_core_launcher_uses_validation_and_exec_wrapper_without_sourcing():
    launcher = (ROOT / "ops" / "a1os-core-launch.sh").read_text(encoding="utf-8")

    assert "a1os_secret_env.py" in launcher
    assert "--check" in launcher and "--exec" in launcher
    assert '. "$CONFIG"' not in launcher
    assert 'chmod 700 "$HOME/.config/a1os"' not in launcher


def test_reconciler_does_not_execute_adapter_without_approval_token(tmp_path, monkeypatch):
    reconciler = load_module("a1os_reconciler_under_test", ROOT / "ops" / "a1os-reconciler.py")
    marker = tmp_path / "adapter-was-not-run"
    monkeypatch.delenv("A1OS_RECONCILER_APPROVAL_TOKEN", raising=False)

    result = reconciler.run_adapter(
        {
            "name": "test-service",
            "type": "application",
            "adapter": ["/data/data/com.termux/files/usr/bin/touch", str(marker)],
        }
    )

    assert result == "adapter-blocked"
    assert not marker.exists()
