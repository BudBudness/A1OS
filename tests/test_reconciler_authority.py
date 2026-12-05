import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "ops" / "a1os-reconciler.py"

spec = importlib.util.spec_from_file_location(
    "a1os_reconciler_authority_test",
    MODULE_PATH,
)
reconciler = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = reconciler
spec.loader.exec_module(reconciler)


def test_disabled_restart_authority_blocks_before_token_lookup(monkeypatch):
    def forbidden_lookup():
        pytest.fail("Approval token must not be consulted")

    monkeypatch.setattr(reconciler, "_get_approval_token", forbidden_lookup)

    result = reconciler.run_adapter({
        "name": "a1os-core",
        "type": "control-plane",
        "restart_authority": False,
        "adapter": ["ops/adapters/restart-core.sh"],
    })

    assert result == "restart-authority-disabled"


def test_enabled_authority_still_requires_approval_token(monkeypatch):
    monkeypatch.setattr(reconciler, "_get_approval_token", lambda: None)

    result = reconciler.run_adapter({
        "name": "test-service",
        "type": "application",
        "restart_authority": True,
        "adapter": ["ops/adapters/restart-core.sh"],
    })

    assert result == "adapter-blocked"


def test_observer_never_executes_adapter(monkeypatch):
    def forbidden_lookup():
        pytest.fail("Observer must not request approval token")

    monkeypatch.setattr(reconciler, "_get_approval_token", forbidden_lookup)

    result = reconciler.run_adapter({
        "name": "cloudflare-edge-observer",
        "type": "observer",
        "restart_authority": False,
        "adapter": [],
    })

    assert result == "observer-only"
