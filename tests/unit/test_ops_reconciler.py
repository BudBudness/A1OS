"""Regression tests for the Termux service reconciler."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "ops" / "a1os-reconciler.py"
SPEC = importlib.util.spec_from_file_location("a1os_reconciler", MODULE_PATH)
reconciler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reconciler)


def test_reconciler_resolves_repository_root():
    assert reconciler.ROOT == REPO_ROOT


def test_adapter_executes_registered_command_through_approval_gated_sandbox(monkeypatch):
    calls = []

    class FakeSandbox:
        async def execute(self, command, **kwargs):
            calls.append((command, kwargs))
            return SimpleNamespace(
                state=SimpleNamespace(value="completed"),
                result={"returncode": 0, "stdout": "", "stderr": ""},
                error=None,
            )

    monkeypatch.setattr(reconciler, "Sandbox", FakeSandbox)
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_TOKEN", "test-approval")
    service = {
        "name": "platform-api",
        "type": "control-plane",
        "adapter": ["ops/adapters/restart-platform-api.sh"],
    }

    assert reconciler.run_adapter(service) == "adapter-ok"
    command, kwargs = calls[0]
    assert command == service["adapter"]
    assert kwargs["approval_token"] == "test-approval"
    assert kwargs["request_id"] == "reconciler-platform-api"
    assert kwargs["payload"]["timeout_seconds"] == reconciler.ADAPTER_TIMEOUT


def test_adapter_fails_when_command_returns_nonzero(monkeypatch):
    class FakeSandbox:
        async def execute(self, command, **kwargs):
            return SimpleNamespace(
                state=SimpleNamespace(value="completed"),
                result={"returncode": 1, "stdout": "", "stderr": "failed"},
                error=None,
            )

    monkeypatch.setattr(reconciler, "Sandbox", FakeSandbox)
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_TOKEN", "test-approval")
    assert reconciler.run_adapter({"name": "platform-api", "adapter": ["false"]}) == "adapter-failed"


def test_adapter_fails_closed_without_approval_token(monkeypatch):
    monkeypatch.delenv("A1OS_RECONCILER_APPROVAL_TOKEN", raising=False)
    assert reconciler.run_adapter({"name": "platform-api", "adapter": ["true"]}) == "adapter-blocked"
