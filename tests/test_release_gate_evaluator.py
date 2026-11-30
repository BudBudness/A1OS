"""Regression tests for fail-closed release gate evaluation."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVALUATOR_PATH = ROOT / "scripts" / "control-plane" / "check_release_gates.py"
MANIFEST_PATH = ROOT / "canonical-control-plane" / "config" / "release-gates.json"

_spec = importlib.util.spec_from_file_location("a1os_release_gate_evaluator", EVALUATOR_PATH)
assert _spec is not None and _spec.loader is not None
_evaluator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_evaluator)


def test_repository_manifest_is_valid_and_remains_blocked():
    manifest = _evaluator.load(MANIFEST_PATH)
    assert len(manifest["gates"]) == len(_evaluator.REQUIRED)
    root_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "static_runtime_root_resolution_contract"
    )
    assert root_gate["status"] == "verified"
    assert "10 passed" in root_gate["evidence"]
    assert "These static tests did not contact services" in root_gate["evidence"]
    service_map_gate = next(
        gate for gate in manifest["gates"] if gate["id"] == "static_service_map_comparison"
    )
    assert service_map_gate["status"] == "verified"
    assert "Runtime ownership remains unverified" in service_map_gate["evidence"]
    probe_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "read_only_runtime_probe_contract"
    )
    assert probe_gate["status"] == "verified"
    assert "do not establish runtime readiness" in probe_gate["evidence"]
    launcher_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "core_launcher_port_guard_contract"
    )
    assert launcher_gate["status"] == "verified"
    assert "No live launcher or service was invoked" in launcher_gate["evidence"]
    api_compatibility_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "platform_api_checkout_compatibility"
    )
    assert api_compatibility_gate["status"] == "unverified"
    assert "57 shared, 10 A1OS-only, 34 restored-only" in api_compatibility_gate["evidence"]
    comparison_tool_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "platform_runtime_comparison_tool_contract"
    )
    assert comparison_tool_gate["status"] == "verified"
    assert "does not import APIs" in comparison_tool_gate["evidence"]
    secret_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "execution_secret_file_loader_contract"
    )
    assert secret_gate["status"] == "verified"
    assert "16 passed" in secret_gate["evidence"]
    assert "Reconciler token delivery remains unverified" in secret_gate["evidence"]
    for gate_id in (
        "runtime_service_ownership",
        "watchdog_schedule_reconciliation",
        "reconciler_approval_token_delivery",
    ):
        gate = next(item for item in manifest["gates"] if item["id"] == gate_id)
        assert gate["status"] == "unverified"
        if gate_id == "runtime_service_ownership":
            assert "PID 25813 running Uvicorn core.api:app" in gate["evidence"]
            assert "HTTP 200 on documented 3011/3013 health routes" in gate["evidence"]
            assert "stdout/stderr point to ~/a1os-core-3011.log" in gate["evidence"]
            assert "PID-to-socket mapping is unavailable" in gate["evidence"]
        elif gate_id == "watchdog_schedule_reconciliation":
            assert "crond down" in gate["evidence"]
            assert "No cron service or spool was changed" in gate["evidence"]
        else:
            assert gate["evidence"] is None
    fail_closed_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "reconciler_fail_closed_without_approval_token"
    )
    assert fail_closed_gate["status"] == "verified"
    assert "restored reconciler implementation remains unverified" in fail_closed_gate["evidence"]
    token_isolation_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "reconciler_token_isolation_contract"
    )
    assert token_isolation_gate["status"] == "verified"
    assert "No real token or service was accessed" in token_isolation_gate["evidence"]
    recovery_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "isolated_reconciler_recovery_contract"
    )
    assert recovery_gate["status"] == "verified"
    assert "12 passed" in recovery_gate["evidence"]
    reconciler_root_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "engineering_reconciler_root_resolution_contract"
    )
    assert reconciler_root_gate["status"] == "verified"
    assert "5 contract tests" in reconciler_root_gate["evidence"]
    watchdog_gate = next(
        gate
        for gate in manifest["gates"]
        if gate["id"] == "isolated_watchdog_contract"
    )
    assert watchdog_gate["status"] == "verified"
    assert "real reconciler" in watchdog_gate["evidence"]
    assert "without contacting real services" in watchdog_gate["evidence"]
    assert manifest["release_status"] == "BLOCKED"
    assert manifest["production_deployment_enabled"] is False


def test_evaluate_returns_blocked_for_unverified_release_gates():
    result = subprocess.run(
        [sys.executable, str(EVALUATOR_PATH), "--evaluate"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "PRODUCTION RELEASE: BLOCKED" in result.stdout
    assert "isolated_staging" in result.stdout
    assert "runtime_service_ownership" in result.stdout


def test_manifest_rejects_duplicate_gate_ids(tmp_path):
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest["gates"].append(dict(manifest["gates"][0]))
    path = tmp_path / "duplicate-gates.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    try:
        _evaluator.load(path)
    except ValueError as exc:
        assert "duplicate release gate id" in str(exc)
    else:
        raise AssertionError("duplicate release gate IDs must be rejected")
