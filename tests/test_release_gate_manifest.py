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
    for gate_id in ("runtime_service_ownership", "isolated_staging"):
        gate = next(item for item in manifest["gates"] if item["id"] == gate_id)
        assert gate["status"] not in EVALUATOR.ACCEPTED

    approval = next(item for item in manifest["gates"] if item["id"] == "release_approval")
    assert approval["status"] in EVALUATOR.APPROVAL_ACCEPTED


def test_release_evaluator_fails_closed_for_unverified_runtime_gates(tmp_path):
    missing_evidence = tmp_path / "runtime-supervision.json"
    result = subprocess.run(
        [
            sys.executable,
            str(EVALUATOR_PATH),
            "--evaluate",
            "--runtime-evidence",
            str(missing_evidence),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "PRODUCTION RELEASE: BLOCKED" in result.stdout
    assert "runtime_service_ownership" in result.stdout
    assert "isolated_staging" in result.stdout
    assert "reconciler_approval_token_delivery" not in result.stdout



def test_runtime_evidence_requires_fresh_matching_process_and_socket_identity(tmp_path):
    import datetime as dt
    import json

    now = dt.datetime.now(dt.timezone.utc)
    service = {
        "service": "core",
        "status": "verified",
        "supervision": {"status": "verified", "pid": 42},
        "health": {"status": "healthy"},
        "socket_ownership": {"status": "verified", "pid": 42},
    }
    report = {
        "schema": "a1os.runtime-supervision-evidence/v1",
        "observed_at_utc": now.isoformat().replace("+00:00", "Z"),
        "passed": True,
        "socket_ownership_verified": True,
        "services": [service],
        "socket_ownership": {
            "passed": True,
            "services": [{"service": "core", "status": "verified", "pid": 42}],
        },
    }
    evidence = tmp_path / "runtime.json"
    evidence.write_text(json.dumps(report), encoding="utf-8")
    assert EVALUATOR.runtime_evidence_valid(evidence, now=now) == (
        True, "fresh_runtime_ownership_verified"
    )

    report["socket_ownership"]["services"][0]["pid"] = 99
    evidence.write_text(json.dumps(report), encoding="utf-8")
    valid, reason = EVALUATOR.runtime_evidence_valid(evidence, now=now)
    assert valid is False
    assert reason == "runtime_evidence_identity_or_health_mismatch"

    report["socket_ownership"]["services"][0]["pid"] = 42
    report["observed_at_utc"] = (now - dt.timedelta(seconds=901)).isoformat().replace("+00:00", "Z")
    evidence.write_text(json.dumps(report), encoding="utf-8")
    valid, reason = EVALUATOR.runtime_evidence_valid(evidence, now=now)
    assert valid is False
    assert reason == "runtime_evidence_stale_or_future"
