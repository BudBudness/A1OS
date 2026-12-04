"""Tests for read-only procfs process identity verification."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "a1os_runtime_identity", ROOT / "ops" / "a1os-runtime-identity.py"
)
assert SPEC and SPEC.loader
identity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(identity)


def process(pid, cmd, cwd="/tmp/a1os", exe="/usr/bin/python3"):
    return {
        "pid": pid, "argv": cmd.split(), "cmdline": cmd,
        "cwd": cwd, "exe": exe, "starttime": str(pid * 10),
    }


def service():
    return {
        "name": "a1os-core",
        "process_identity": {
            "executable": "/usr/bin/python3",
            "cwd": "/tmp/a1os",
            "argv_contains": ["uvicorn", "core.api:app", "--port 3011"],
        },
    }


def test_verifies_one_exact_process():
    result = identity.verify_service(
        service(), [process(101, "python3 -m uvicorn core.api:app --port 3011")]
    )
    assert result["status"] == "verified"
    assert result["pid"] == 101


def test_rejects_no_matching_process():
    result = identity.verify_service(service(), [])
    assert result["status"] == "blocked"
    assert result["reason"] == "process_identity_not_unique"


def test_rejects_ambiguous_processes():
    procs = [
        process(101, "python3 -m uvicorn core.api:app --port 3011"),
        process(102, "python3 -m uvicorn core.api:app --port 3011"),
    ]
    result = identity.verify_service(service(), procs)
    assert result["status"] == "blocked"
    assert result["matches"] == 2


def test_rejects_wrong_working_directory():
    result = identity.verify_service(
        service(),
        [process(101, "python3 -m uvicorn core.api:app --port 3011", cwd="/tmp/other")],
    )
    assert result["status"] == "blocked"


def test_rejects_incomplete_identity_contract():
    result = identity.verify_service(
        {"name": "broken", "process_identity": {"executable": "python3"}}, []
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "identity_contract_incomplete"


def test_report_never_claims_socket_ownership():
    report = identity.verify_config(
        {"services": [service()]},
        [process(101, "python3 -m uvicorn core.api:app --port 3011")],
    )
    assert report["passed"] is True
    assert report["socket_ownership_verified"] is False
