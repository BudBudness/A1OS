"""Approval-token boundary tests for the A1OS reconciler."""

import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECONCILER_PATH = ROOT / "ops" / "a1os-reconciler.py"


def _load_reconciler(tmp_path: Path, monkeypatch):
    checkout = tmp_path / "A1OS"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "ops" / "adapters").mkdir(parents=True)
    (checkout / "state").mkdir()
    (checkout / "logs").mkdir()
    adapter = checkout / "ops" / "adapters" / "restart-fixture.sh"
    adapter.write_text(
        '#!/bin/sh\n'
        'if [ -n "${A1OS_RECONCILER_APPROVAL_TOKEN:-}" ] || '
        ' [ -n "${A1OS_RECONCILER_APPROVAL_FILE:-}" ]; then exit 9; fi\n'
        'printf "executed" > "$A1OS_TEST_MARKER"\n',
        encoding="utf-8",
    )
    adapter.chmod(0o700)
    (checkout / "ops" / "services.json").write_text(
        json.dumps(
            {
                "services": [
                    {
                        "name": "fixture",
                        "type": "application",
                        "health_local": "http://127.0.0.1:9/health",
                        "database": None,
                        "adapter": ["ops/adapters/restart-fixture.sh"],
                        "boot_order": 1,
                    }
                ],
                "external_observer": None,
            }
        ),
        encoding="utf-8",
    )
    marker = tmp_path / "adapter-executed.txt"
    monkeypatch.setenv("A1OS_ROOT", str(checkout))
    monkeypatch.setenv("A1OS_TEST_MARKER", str(marker))
    monkeypatch.delenv("A1OS_RECONCILER_APPROVAL_TOKEN", raising=False)
    monkeypatch.delenv("A1OS_RECONCILER_APPROVAL_FILE", raising=False)
    name = "_a1os_reconciler_approval_test"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, RECONCILER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module, checkout, marker


def test_reconciler_blocks_adapter_without_approval_token(tmp_path, monkeypatch):
    reconciler, _checkout, marker = _load_reconciler(tmp_path, monkeypatch)
    service = {
        "name": "fixture",
        "type": "application",
        "adapter": ["ops/adapters/restart-fixture.sh"],
    }

    assert reconciler.run_adapter(service) == "adapter-blocked"
    assert not marker.exists()


def test_reconciler_runs_approved_adapter_without_leaking_token(tmp_path, monkeypatch):
    reconciler, _checkout, marker = _load_reconciler(tmp_path, monkeypatch)
    secret_dir = tmp_path / ".config" / "a1os"
    secret_dir.mkdir(parents=True, mode=0o700)
    secret_file = secret_dir / "reconciler-approval.env"
    secret_file.write_text(
        "A1OS_RECONCILER_APPROVAL_TOKEN=synthetic-approval-token\n",
        encoding="utf-8",
    )
    secret_file.chmod(0o600)
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_FILE", str(secret_file))
    service = {
        "name": "fixture",
        "type": "application",
        "adapter": ["ops/adapters/restart-fixture.sh"],
    }

    assert reconciler.run_adapter(service) == "adapter-ok"
    assert marker.read_text(encoding="utf-8") == "executed"


def test_reconciler_rejects_unsafe_approval_file(tmp_path, monkeypatch):
    reconciler, _checkout, marker = _load_reconciler(tmp_path, monkeypatch)
    secret_dir = tmp_path / ".config" / "a1os"
    secret_dir.mkdir(parents=True, mode=0o700)
    secret_file = secret_dir / "reconciler-approval.env"
    secret_file.write_text(
        "A1OS_RECONCILER_APPROVAL_TOKEN=synthetic-approval-token\n",
        encoding="utf-8",
    )
    secret_file.chmod(0o644)
    monkeypatch.setenv("A1OS_RECONCILER_APPROVAL_FILE", str(secret_file))
    service = {
        "name": "fixture",
        "type": "application",
        "adapter": ["ops/adapters/restart-fixture.sh"],
    }

    assert reconciler.run_adapter(service) == "adapter-blocked"
    assert not marker.exists()
