"""Exercise reconciler outcomes with temporary state and mocked side effects."""

import importlib.util
import json
import sys
from pathlib import Path

from importlib.machinery import SourceFileLoader

import pytest


ROOT = Path(__file__).resolve().parents[1]
RECONCILER_PATH = ROOT / "ops" / "a1os-reconciler.py"
_loader = SourceFileLoader("a1os_reconciler_isolated_tests", str(RECONCILER_PATH))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
assert _spec is not None
reconciler = importlib.util.module_from_spec(_spec)
sys.modules[_loader.name] = reconciler
_loader.exec_module(reconciler)


def import_reconciler(name):
    loader = SourceFileLoader(name, str(RECONCILER_PATH))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


def make_checkout(path):
    (path / ".git").mkdir(parents=True)
    (path / "ops").mkdir()
    (path / "ops" / "services.json").write_text(
        json.dumps(
            {
                "services": [
                    {
                        "name": "fixture-service",
                        "type": "observer",
                        "health_local": "external",
                        "database": None,
                        "adapter": [],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def test_reconciler_defaults_to_its_own_checkout(monkeypatch):
    monkeypatch.delenv("A1OS_ROOT", raising=False)

    loaded = import_reconciler("a1os_reconciler_default_root_test")

    assert Path(loaded.ROOT) == ROOT
    assert Path(loaded.REGISTRY) == ROOT / "ops" / "services.json"


def test_reconciler_honors_explicit_root_override(tmp_path, monkeypatch):
    selected = make_checkout(tmp_path / "selected-A1OS")
    monkeypatch.setenv("A1OS_ROOT", str(selected))

    loaded = import_reconciler("a1os_reconciler_override_root_test")

    assert Path(loaded.ROOT) == selected.resolve()
    assert Path(loaded.REGISTRY) == selected / "ops" / "services.json"


def test_reconciler_fails_closed_for_missing_override(tmp_path, monkeypatch):
    monkeypatch.setenv("A1OS_ROOT", str(tmp_path / "missing-A1OS"))

    with pytest.raises(ValueError, match="not a directory"):
        import_reconciler("a1os_reconciler_missing_root_test")


def test_reconciler_fails_closed_for_empty_override(monkeypatch):
    monkeypatch.setenv("A1OS_ROOT", "")

    with pytest.raises(ValueError, match="A1OS_ROOT is empty"):
        import_reconciler("a1os_reconciler_empty_root_test")


def test_reconciler_fails_closed_for_invalid_service_map(tmp_path, monkeypatch):
    selected = make_checkout(tmp_path / "invalid-A1OS")
    services = json.loads((selected / "ops" / "services.json").read_text())
    services["services"].append(
        {
            "name": "duplicate-port",
            "type": "application",
            "health_local": "http://127.0.0.1:3013/health",
            "database": None,
            "adapter": [],
        }
    )
    services["services"][0]["health_local"] = "http://127.0.0.1:3013/health"
    (selected / "ops" / "services.json").write_text(json.dumps(services))
    monkeypatch.setenv("A1OS_ROOT", str(selected))

    with pytest.raises(RuntimeError, match="duplicate configured health port 3013"):
        import_reconciler("a1os_reconciler_invalid_map_test")


def _write_approval_file(tmp_path, content):
    secret_dir = tmp_path / "private"
    secret_dir.mkdir(mode=0o700)
    secret_file = secret_dir / "approval.env"
    secret_file.write_text(content, encoding="utf-8")
    secret_file.chmod(0o600)
    secret_dir.chmod(0o700)
    return secret_file


def test_reconciler_loads_approval_token_from_protected_file(tmp_path, monkeypatch):
    secret_file = _write_approval_file(
        tmp_path, "A1OS_RECONCILER_APPROVAL_TOKEN=synthetic-test-token\n"
    )
    monkeypatch.delenv("A1OS_RECONCILER_APPROVAL_TOKEN", raising=False)
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_FILE", str(secret_file))

    assert reconciler._get_approval_token() == "synthetic-test-token"


def test_reconciler_fails_closed_for_unsafe_approval_file(tmp_path, monkeypatch):
    secret_file = _write_approval_file(
        tmp_path, "A1OS_RECONCILER_APPROVAL_TOKEN=synthetic-test-token\n"
    )
    secret_file.chmod(0o644)
    monkeypatch.delenv("A1OS_RECONCILER_APPROVAL_TOKEN", raising=False)
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_FILE", str(secret_file))

    assert reconciler._get_approval_token() is None


def test_reconciler_prefers_explicit_process_token_without_file_read(
    monkeypatch,
):
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_TOKEN", "synthetic-process-token")
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_FILE", "/no/such/secret-file")

    assert reconciler._get_approval_token() == "synthetic-process-token"


async def test_adapter_child_does_not_inherit_approval_material(monkeypatch):
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_TOKEN", "synthetic-process-token")
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_FILE", "/synthetic/private/approval.env")
    check_environment = (
        "import os; "
        "print('clean' if not any(key in os.environ for key in "
        "('A1OS_RECONCILER_APPROVAL_TOKEN', 'A1OS_RECONCILER_APPROVAL_FILE')) "
        "else 'leaked')"
    )

    result = await reconciler.execute_adapter(
        type("Request", (), {"payload": {"cmd_list": [sys.executable, "-c", check_environment]}})()
    )

    assert result["returncode"] == 0
    assert result["stdout"].strip() == "clean"
    assert "synthetic-process-token" not in result["stdout"]
    assert "synthetic-process-token" not in result["stderr"]


def configure_isolated_reconciler(tmp_path, monkeypatch, services):
    registry = tmp_path / "ops" / "services.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"services": services}), encoding="utf-8")
    monkeypatch.setattr(reconciler, "ROOT", str(tmp_path))
    monkeypatch.setattr(reconciler, "REGISTRY", str(registry))
    monkeypatch.setattr(reconciler, "STATUS_FILE", str(tmp_path / "state" / "status.json"))
    monkeypatch.setattr(reconciler, "LOG_FILE", str(tmp_path / "logs" / "reconciler.log"))
    monkeypatch.setattr(reconciler, "external_status", lambda _url: {})
    monkeypatch.setattr(reconciler.os, "umask", lambda _mask: 0o022)
    monkeypatch.setattr(reconciler.time, "sleep", lambda _seconds: None)


def service(name="isolated-api"):
    return {
        "name": name,
        "type": "application",
        "health_local": "http://127.0.0.1:39999/health",
        "adapter": ["ops/adapters/restart-isolated-api.sh"],
        "boot_order": 10,
    }


def read_status(tmp_path):
    return json.loads((tmp_path / "state" / "status.json").read_text(encoding="utf-8"))


def test_unhealthy_service_recovers_after_adapter_and_probe(tmp_path, monkeypatch):
    configure_isolated_reconciler(tmp_path, monkeypatch, [service()])
    probe_results = iter([None, 204])
    adapter_calls = []
    monkeypatch.setattr(reconciler, "probe", lambda _url: next(probe_results))
    monkeypatch.setattr(
        reconciler,
        "run_adapter",
        lambda item: adapter_calls.append(item["name"]) or "adapter-ok",
    )

    assert reconciler.main() == 0

    status = read_status(tmp_path)
    assert status["overall"] == "ok"
    assert status["services"] == [
        {
            "name": "isolated-api",
            "status": "recovered",
            "http": 204,
            "adapter": "adapter-ok",
            "recovery_probes": 1,
        }
    ]
    assert adapter_calls == ["isolated-api"]


def test_healthy_service_is_idempotently_left_alone(tmp_path, monkeypatch):
    configure_isolated_reconciler(tmp_path, monkeypatch, [service()])
    monkeypatch.setattr(reconciler, "probe", lambda _url: 200)
    adapter_calls = []
    monkeypatch.setattr(reconciler, "run_adapter", lambda item: adapter_calls.append(item))

    assert reconciler.main() == 0
    assert reconciler.main() == 0

    status = read_status(tmp_path)
    assert status["overall"] == "ok"
    assert status["services"] == [{"name": "isolated-api", "status": "ok", "http": 200}]
    assert adapter_calls == []


def test_failed_adapter_is_recorded_without_recovery_probes(tmp_path, monkeypatch):
    configure_isolated_reconciler(tmp_path, monkeypatch, [service()])
    monkeypatch.setattr(reconciler, "probe", lambda _url: None)
    monkeypatch.setattr(reconciler, "run_adapter", lambda _item: "adapter-blocked")

    assert reconciler.main() == 1

    status = read_status(tmp_path)
    assert status["overall"] == "down"
    assert status["services"] == [
        {
            "name": "isolated-api",
            "status": "down",
            "adapter": "adapter-blocked",
            "recovery_probes": 0,
        }
    ]
