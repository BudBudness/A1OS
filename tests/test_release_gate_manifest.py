"""Release-gate manifest contract tests."""

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVALUATOR_PATH = ROOT / "scripts" / "control-plane" / "check_release_gates.py"
MANIFEST_PATH = ROOT / "canonical-control-plane" / "config" / "release-gates.json"
SPEC = importlib.util.spec_from_file_location("a1os_release_gate_test", EVALUATOR_PATH)
assert SPEC is not None and SPEC.loader is not None
EVALUATOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = EVALUATOR
SPEC.loader.exec_module(EVALUATOR)


def test_release_gate_manifest_is_complete_and_remains_blocked():
    manifest = EVALUATOR.load(MANIFEST_PATH)
    assert len(manifest["gates"]) == len(EVALUATOR.REQUIRED)
    assert manifest["release_status"] == "BLOCKED"
    assert manifest["production_deployment_enabled"] is False
    for gate_id in (
        "runtime_service_ownership",
        "platform_api_checkout_compatibility",
        "watchdog_schedule_reconciliation",
        "reconciler_approval_token_delivery",
        "isolated_staging",
        "backup_restore_and_rollback",
        "independent_runtime_verification",
        "release_approval",
    ):
        gate = next(item for item in manifest["gates"] if item["id"] == gate_id)
        assert gate["status"] not in EVALUATOR.ACCEPTED


def test_release_evaluator_fails_closed_for_unverified_runtime_gates():
    result = subprocess.run(
        [sys.executable, str(EVALUATOR_PATH), "--evaluate"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "PRODUCTION RELEASE: BLOCKED" in result.stdout
    assert "runtime_service_ownership" in result.stdout
    assert "reconciler_approval_token_delivery" in result.stdout
