#!/usr/bin/env python3
"""Fail-closed release gate evaluator for the canonical control plane."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

REQUIRED = {
    "canonical_engineering_contract",
    "engineering_contract_integrity",
    "engineering_preflight",
    "security_and_provider_boundary",
    "engineering_workflow",
    "isolated_staging",
    "backup_restore_and_rollback",
    "independent_runtime_verification",
    "release_approval",
    "branch_protection_required_checks",
    "protected_environment_reviewers",
    "static_runtime_root_resolution_contract",
    "execution_secret_file_loader_contract",
    "core_launcher_port_guard_contract",
    "read_only_runtime_probe_contract",
    "platform_runtime_comparison_tool_contract",
    "reconciler_approval_token_contract",
    "isolated_watchdog_contract",
    "platform_api_bootstrap_secret_contract",
    "full_repository_test_suite",
    "cloudflare_d1_queue_contract",
    "runtime_service_ownership",
    "platform_api_checkout_compatibility",
    "watchdog_schedule_reconciliation",
    "reconciler_approval_token_delivery",
    "platform_api_launcher_safety_contract",
}
ACCEPTED = {"verified", "ci_verified"}
APPROVAL_ACCEPTED = {"authorized"}
RUNTIME_EVIDENCE_MAX_AGE_SECONDS = 900


def runtime_evidence_valid(path: Path, *, now: dt.datetime | None = None) -> tuple[bool, str]:
    """Validate fresh combined supervision, health and listener-owner evidence."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        observed = dt.datetime.fromisoformat(report["observed_at_utc"].replace("Z", "+00:00"))
        current = now or dt.datetime.now(dt.timezone.utc)
        age = (current - observed).total_seconds()
        if age < -60 or age > RUNTIME_EVIDENCE_MAX_AGE_SECONDS:
            return False, "runtime_evidence_stale_or_future"
        if report.get("schema") != "a1os.runtime-supervision-evidence/v1":
            return False, "runtime_evidence_schema_invalid"
        if report.get("passed") is not True or report.get("socket_ownership_verified") is not True:
            return False, "runtime_evidence_not_passed"
        services = report.get("services")
        ownership = report.get("socket_ownership")
        owned_services = ownership.get("services") if isinstance(ownership, dict) else None
        if not isinstance(services, list) or not services or not isinstance(owned_services, list):
            return False, "runtime_evidence_services_missing"
        service_names = [item.get("service") for item in services if isinstance(item, dict)]
        owner_names = [item.get("service") for item in owned_services if isinstance(item, dict)]
        if len(service_names) != len(services) or len(owner_names) != len(owned_services):
            return False, "runtime_evidence_service_record_invalid"
        if len(set(service_names)) != len(service_names) or set(service_names) != set(owner_names):
            return False, "runtime_evidence_service_set_mismatch"
        owner_map = {item["service"]: item for item in owned_services}
        for item in services:
            supervision = item.get("supervision", {})
            health = item.get("health", {})
            socket_item = item.get("socket_ownership", {})
            owner = owner_map[item["service"]]
            pid = supervision.get("pid")
            if (
                item.get("status") != "verified"
                or supervision.get("status") != "verified"
                or health.get("status") != "healthy"
                or socket_item.get("status") != "verified"
                or owner.get("status") != "verified"
                or not isinstance(pid, int)
                or socket_item.get("pid") != pid
                or owner.get("pid") != pid
            ):
                return False, "runtime_evidence_identity_or_health_mismatch"
        return True, "fresh_runtime_ownership_verified"
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return False, "runtime_evidence_unavailable_or_invalid"


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1:
        raise ValueError("unsupported release gate schema_version")
    ids = [gate.get("id") for gate in data.get("gates", [])]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate release gate id")
    missing = REQUIRED - set(ids)
    if missing:
        raise ValueError("missing required gates: " + ", ".join(sorted(missing)))
    if data.get("platform") != ["GitHub", "Cloudflare", "Termux"]:
        raise ValueError("canonical platform must remain GitHub + Cloudflare + Termux")
    return data

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path("canonical-control-plane/config/release-gates.json"))
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument(
        "--runtime-evidence",
        type=Path,
        default=Path.home() / ".cache" / "a1os" / "final-acceptance" / "runtime-supervision.json",
    )
    args = parser.parse_args()
    try:
        data = load(args.manifest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"RELEASE GATE CONFIGURATION: FAIL: {exc}")
        return 1
    print(f"Release status: {data.get('release_status')}")
    print(f"Production deployment enabled: {data.get('production_deployment_enabled')}")
    if not args.evaluate:
        print(f"Release gate manifest: VALID ({len(data['gates'])} gates)")
        return 0
    gaps = []
    for gate in data["gates"]:
        if gate.get("id") == "release_approval":
            accepted = gate.get("status") in APPROVAL_ACCEPTED
        else:
            accepted = gate.get("status") in ACCEPTED
        if gate.get("id") == "runtime_service_ownership":
            accepted, reason = runtime_evidence_valid(args.runtime_evidence)
            if not accepted:
                print(f"RUNTIME OWNERSHIP EVIDENCE: BLOCKED ({reason})")
        if not accepted or not gate.get("evidence"):
            gaps.append(gate)
    if gaps or data.get("release_status") != "READY" or data.get("production_deployment_enabled") is not True:
        for gate in gaps:
            print(f"BLOCKED: {gate['id']} status={gate.get('status')} evidence={gate.get('evidence')}")
        print("PRODUCTION RELEASE: BLOCKED")
        return 2
    print("PRODUCTION RELEASE: READY")
    return 0

if __name__ == "__main__":
    sys.exit(main())
